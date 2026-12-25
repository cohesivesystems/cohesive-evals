"""Verify PostgreSQL checkpoint ambiguity against independent snapshots and provider calls."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    """Describe the interrupted write and whether reconnection is permitted."""

    checkpoint: str
    committed: bool
    reconnect: bool = False
    crash: bool = False


CASES = {
    "brief-before": Scenario("payment", committed=False, reconnect=True),
    "brief-after": Scenario("payment", committed=True, reconnect=True),
    "payment-before": Scenario("payment", committed=False),
    "payment-after": Scenario("payment", committed=True),
    "finish-before": Scenario("finish", committed=False),
    "finish-after": Scenario("finish", committed=True),
}
RESTART_CASES = {
    f"{point}-{side}": Scenario(point, committed=side == "after", crash=True)
    for point in ("admit", "payment", "finish")
    for side in ("before", "after")
}


# The same checkpoints as restart, with an acknowledged write missing on the successor.
LAG_CASES = {f"{point}-lost": point for point in ("admit", "payment", "finish")}


def server_args(standby="fixture_absent"):
    """Use local durability and optionally register a synchronous standby."""
    return (
        "-c",
        "synchronous_commit=local",
        "-c",
        f"synchronous_standby_names={standby}",
    )


def check_worker(process, steps, revision):
    """Require a single worker report at the revision independently read from the store."""
    if process["exit"] != 0 or len(process["messages"]) != 1:
        raise ValueError("Missing clean worker exit or unique report")
    report = process["messages"][0]
    if report["steps"] != steps or report["revision"] != revision:
        raise ValueError("Wrong worker result or revision")
    return report["failure"]


def check_failure(case, failure):
    """Verify the PostgreSQL wait, the selected SDK write and every physical attempt."""
    expected = (
        "activation-commit/"
        if case.checkpoint == "finish"
        else "operation-ledger-commit/"
    )
    barrier = "SyncRep" if case.committed else "advisory"
    if case.crash:
        # The server stays down until both fresh connections have failed.
        attempts = ["disconnect", "ConnectionRefused", "ConnectionRefused"]
    else:
        # Only the backend died. PostgreSQL can still reject new connections
        # with a SQLSTATE or serve an immediate retry of the original write.
        first = "disconnect" if case.committed else "57P01"
        retry = "Replayed" if case.committed else "Applied"
        attempts = [first, retry] if case.reconnect else [first, "55000", "55000"]
    if (
        failure["barrier"] != barrier
        or failure["attempts"] != attempts
        or (not case.crash and failure["closed"] != (not case.reconnect))
        or not failure["commit"].startswith(expected)
        or failure["revision"] <= 0
    ):
        raise ValueError("Wrong commit boundary, failure or retry sequence")


def check_snapshot(
    order,
    state,
    owner,
    fence,
    *,
    payment=None,
    terminal=True,
    lookup=False,
    payment_attempts=1,
):
    """Reconstruct the exact receipt, inbox and trace requirements at one observed cut."""
    operations = {}
    for name in ("reserve", "authorize", "book"):
        if name == "book" and payment:
            break
        status = payment if name == "authorize" and payment else "Dispositioned"
        operations[name] = {
            "status": status,
            "attempts": payment_attempts if name == "authorize" else 1,
            "lookups": int(lookup and name == "authorize"),
            "acknowledged": f"{order}/{name}"
            if status in ("Acknowledged", "Dispositioned")
            else None,
            "admission": "Accepted" if status == "Dispositioned" else None,
        }
    consumed = 1 if payment else (3 if terminal else 2)
    inbox = sum(op["admission"] == "Accepted" for op in operations.values())
    if (
        state["owner"] != f"worker-{owner}"
        or state["fence"] != fence
        or state["operations"] != operations
        or state["terminal"] != ("Completed" if terminal else "None")
        or state["trace"] != ("TerminalReached" if terminal else "WaitRegistered")
        or state["bound"] is not True
        or state["activations"] != consumed + 1
        or state["inbox"] != inbox
        or state["consumed"] != consumed
    ):
        raise ValueError("Incomplete or inconsistent PostgreSQL checkpoint")


def check_case(row, *, scenarios=CASES):
    """Prove atomic persistence, fenced restart and one provider effect per request."""
    case = scenarios[row["order"]]
    start = row["start"]
    fault = start["messages"][0]["failure"]
    check_failure(case, fault)
    prior = fault["revision"]
    if case.reconnect:
        check_worker(start, ["Applied"], row["cut"]["revision"])
    else:
        check_worker(start, ["CommitOutcomeUnknown"], prior)
    return {
        "attempts": fault["attempts"],
        "workerResult": start["messages"][0]["steps"][0],
        **check_outcome(
            row, case.checkpoint, prior, visible=case.committed, reconnect=case.reconnect
        ),
    }


def check_lag_case(row):
    """Require a locally acknowledged checkpoint and its exact predecessor after promotion."""
    order = row["order"]
    point = LAG_CASES[order]
    start = row["start"]
    if start["exit"] != 79 or len(start["messages"]) != 1:
        raise ValueError("Missing worker exit after local commit")
    write = start["messages"][0]
    prior = write["prior"]
    local = row["local"]
    prefix = "activation-commit/" if point == "finish" else "operation-ledger-commit/"
    if (
        write["disposition"] != "Applied"
        or not write["commit"].startswith(prefix)
        or prior <= 0
        or write["revision"] != prior + 1
        or local["revision"] != write["revision"]
        or row["replica"] != row["cut"]
    ):
        raise ValueError("Missing local commit or changed standby snapshot")
    check_snapshot(
        order,
        local,
        start["worker"],
        1,
        payment={"admit": "Dispositioned", "payment": "Acknowledged"}.get(point),
        terminal=point == "finish",
    )
    # The promoted database must expose the exact pre-commit state. Validate
    # recovery and provider effects against that state, independently of the old primary.
    return {
        "localRevision": local["revision"],
        "localTerminal": local["terminal"],
        "promotedRevision": row["cut"]["revision"],
        "finalRevision": row["final"]["revision"],
        "split": write["split"],
        **check_outcome(row, point, prior, visible=False),
    }


def check_outcome(row, point, prior, *, visible, reconnect=False):
    """Check the surviving revision, recovery steps, provider ledger and terminal replay."""
    order = row["order"]
    start, cut, recovery = row["start"], row["cut"], row["recovery"]
    final, replay = row["final"], row["replay"]
    if (recovery is None) != reconnect:
        raise ValueError("Unexpected restart policy")
    actors = [start, replay] if reconnect else [start, recovery, replay]
    if len({actor["worker"] for actor in actors}) != len(actors):
        raise ValueError("Expected separate worker processes")

    owner = start["worker"]
    terminal = reconnect or (point == "finish" and visible)
    awaiting_payment = not reconnect and point in ("payment", "admit")
    lookup = awaiting_payment and point == "payment" and not visible
    if reconnect:
        if cut["revision"] <= prior:
            raise ValueError("Retry did not advance the order")
    else:
        if cut["revision"] != prior + int(visible):
            raise ValueError("Expected exactly zero or one durable checkpoint change")
        status = None
        if point == "admit":
            status = "Dispositioned" if visible else "Acknowledged"
        elif awaiting_payment:
            status = "Acknowledged" if visible else "Dispatched"
        check_snapshot(order, cut, owner, 1, payment=status, terminal=terminal)
        steps = ["Replayed"] if terminal else ["Applied"]
        if lookup:
            steps.insert(0, "Unsupported")
        if check_worker(recovery, steps, final["revision"]) is not None:
            raise ValueError("Fault injection reached a recovery worker")

    if terminal:
        if cut != final:
            raise ValueError("Restart mutated completed order")
    else:
        owner = recovery["worker"]
        if final["revision"] <= cut["revision"]:
            raise ValueError("Recovery left the checkpoint unchanged")
    check_snapshot(order, final, owner, 1 if terminal else 2, lookup=lookup)
    if (
        check_worker(replay, ["Replayed"], final["revision"]) is not None
        or row["after"] != final
    ):
        raise ValueError("Fresh replay changed the order")

    payment = ["reserve", "applied-reserve", "authorize", "applied-authorize"]
    complete = (
        payment + (["found-authorize"] if lookup else []) + ["book", "applied-book"]
    )
    if (
        row["initial"] != (payment if awaiting_payment else complete)
        or row["completed"] != complete
        or row["ledger"] != complete
    ):
        raise ValueError("Unexpected provider calls before or after restart")
    return {
        "cut": cut["terminal"],
        "payment": cut["operations"]["authorize"]["status"],
        "lookups": complete.count("found-authorize"),
        "terminal": final["terminal"],
        "fence": final["fence"],
    }


def wal_position(lsn):
    """Convert PostgreSQL's two hexadecimal WAL coordinates into an ordered byte offset."""
    if not re.fullmatch(r"[0-9A-F]{1,8}/[0-9A-F]{1,8}", lsn):
        raise ValueError("Invalid WAL position")
    high, low = lsn.split("/")
    return (int(high, 16) << 32) + int(low, 16)


def check_redo(before, restart, result):
    """Require redo from the original checkpoint on the restarted server."""
    start = wal_position(restart["redoStart"])
    end = wal_position(restart["redoEnd"])
    if before["checkpointRedo"] != restart["redoStart"] or not (
        0 < start < end < wal_position(restart["flushed"])
    ):
        raise ValueError("Missing or inconsistent crash redo")
    result["redo"] = [restart["redoStart"], restart["redoEnd"]]
    return start


def check_standby(before, promotion):
    """Verify a streaming, distinct standby became writable on the next timeline."""
    timeline = before["timeline"]
    if (
        before["standbyCluster"] != before["cluster"]
        or before["standbyStarted"] != promotion["started"]
        or before["inRecovery"] is not True
        or before["standbyFsync"] != "on"
        or before["standbyFullPages"] != "on"
        or before["sender"] != before["port"]
        or before["port"] == before["nextPort"]
        or before["nextPort"] != promotion["port"]
        or before["receivedTimeline"] != timeline
        or promotion["timeline"] != timeline + 1
    ):
        raise ValueError("Wrong standby, replication source or promotion timeline")


def check_promotion(before, promotion, result):
    """Verify the received WAL covers the commit cut and survives the timeline change."""
    check_standby(before, promotion)
    start = wal_position(before["flushed"])
    boundary = wal_position(promotion["boundary"])
    received = wal_position(promotion["received"])
    replayed = wal_position(promotion["replayed"])
    applied = wal_position(promotion["applied"])
    # The new timeline branches from replay, not necessarily the last byte
    # received on the old timeline. Verify durability on each side separately.
    if not (
        0 < start < boundary <= received
        and start < replayed <= applied <= received
        and applied < wal_position(promotion["flushed"])
    ):
        raise ValueError("Missing standby WAL or inconsistent replay positions")
    # A pre-commit flush can end inside a record. Only a committed write
    # requires replay through the observed commit boundary after promotion.
    if promotion["barrier"] == "SyncRep":
        if promotion["pause"] != "paused" or not replayed < boundary <= applied:
            raise ValueError("No evidence of a flushed but unapplied commit")
    elif promotion["pause"] != "not paused":
        raise ValueError("Unexpected replay pause before local commit")
    record_promotion(before, promotion, result)
    return start


def record_promotion(before, promotion, result):
    """Include both timelines and WAL observations in the independently verified report."""
    result["timeline"] = [before["timeline"], promotion["timeline"]]
    result["wal"] = {
        key: promotion[key] for key in ("boundary", "received", "replayed", "applied")
    }


def check_lag(before, promotion, result):
    """Prove the disconnected standby stayed behind the first byte of the selected write."""
    check_standby(before, promotion)
    split = result["split"]
    start = wal_position(before["flushed"])
    prior = wal_position(split["prior"])
    received = wal_position(promotion["received"])
    applied = wal_position(promotion["applied"])
    boundary = wal_position(promotion["boundary"])
    if not (
        promotion["pause"] == "not paused"
        and 0 < start < prior <= wal_position(promotion["replayed"]) <= applied
        and applied <= received == wal_position(split["received"])
        and received <= wal_position(split["start"]) < boundary
        and applied < wal_position(promotion["flushed"])
    ):
        raise ValueError("Missing WAL gap or incomplete preceding checkpoint")
    record_promotion(before, promotion, result)
    return start


def commit_signal(row):
    """Identify the backend blocked in commit in the two in-flight crash studies."""
    failure = row["start"]["messages"][0]["failure"]
    return failure["backend"], failure["barrier"]


def lag_signal(row):
    """Match the driver's independent inspection session to the supervisor's observation."""
    return row["lag"]["controller"], "disconnected"


def check_server_history(data, results, *, event, verify, signal=commit_signal):
    """Verify consecutive primary deaths and retention of orders across the entire trial."""
    events = (
        (row["before"], row[event], signal(row), results[row["order"]])
        for row in data["cases"]
    )
    check_server_chain(events, verify)
    check_retained(data)


def check_server_chain(events, verify):
    """Check ordered server deaths and WAL continuity, including repeated promotions per order."""
    previous = None
    for before, server, (backend, barrier), result in events:
        if (
            not before["cluster"].isdecimal()
            or before["cluster"] != server["cluster"]
            or before["fsync"] != "on"
            or before["fullPages"] != "on"
            or not 0 < before["started"] < server["started"]
            or len({server["prior"], server["current"], server["backend"]}) != 3
            or min(server["prior"], server["current"], server["backend"]) <= 1
            or server["status"] != 137
            or server["inRecovery"] is not False
            or server["barrier"] != barrier
            or server["backend"] != backend
        ):
            raise ValueError("Wrong cluster, postmaster exit or interrupted backend")
        start = verify(before, server, result)
        if previous and (
            before["cluster"] != previous["cluster"]
            or before["started"] != previous["started"]
            or server["prior"] != previous["current"]
            or before.get("timeline") != previous.get("timeline")
            or before.get("port") != previous.get("port")
            or start < wal_position(previous["flushed"])
        ):
            raise ValueError("Discontinuous server restart history")
        previous = server


def check_retained(data):
    """Require every completed or blocked order to survive the last database crash."""
    if data["retained"] != {row["order"]: row["final"] for row in data["cases"]}:
        raise ValueError("Earlier order changed after a later crash")
