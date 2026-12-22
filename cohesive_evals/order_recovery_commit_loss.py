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
SERVER_ARGS = (
    "-c",
    "synchronous_commit=local",
    "-c",
    "synchronous_standby_names=fixture_absent",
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
    order, state, owner, fence, *, payment=None, terminal=True, lookup=False
):
    """Reconstruct the exact receipt, inbox and trace requirements at one observed cut."""
    operations = {}
    for name in ("reserve", "authorize", "book"):
        if name == "book" and payment:
            break
        status = payment if name == "authorize" and payment else "Dispositioned"
        operations[name] = {
            "status": status,
            "attempts": 1,
            "lookups": int(lookup and name == "authorize"),
            "acknowledged": None if status == "Dispatched" else f"{order}/{name}",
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
    order = row["order"]
    case = scenarios[order]
    start, cut, recovery = row["start"], row["cut"], row["recovery"]
    final, replay = row["final"], row["replay"]
    if (recovery is None) != case.reconnect:
        raise ValueError("Unexpected restart policy")
    actors = [start, replay] if case.reconnect else [start, recovery, replay]
    if len({actor["worker"] for actor in actors}) != len(actors):
        raise ValueError("Expected separate worker processes")

    fault = start["messages"][0]["failure"]
    check_failure(case, fault)
    prior = fault["revision"]
    owner = start["worker"]
    terminal = case.reconnect or (case.checkpoint == "finish" and case.committed)
    awaiting_payment = not case.reconnect and case.checkpoint in ("payment", "admit")
    lookup = awaiting_payment and case.checkpoint == "payment" and not case.committed
    if case.reconnect:
        check_worker(start, ["Applied"], cut["revision"])
        if cut["revision"] <= prior:
            raise ValueError("Retry did not advance the order")
    else:
        check_worker(start, ["CommitOutcomeUnknown"], prior)
        if cut["revision"] != prior + int(case.committed):
            raise ValueError("Expected exactly zero or one durable checkpoint change")
        status = None
        if case.checkpoint == "admit":
            status = "Dispositioned" if case.committed else "Acknowledged"
        elif awaiting_payment:
            status = "Acknowledged" if case.committed else "Dispatched"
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
        "attempts": fault["attempts"],
        "workerResult": start["messages"][0]["steps"][0],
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


def check_restarts(data, results):
    """Require a single cluster, a new postmaster and crash redo at each selected commit."""
    previous = None
    for row in data["cases"]:
        before = row["before"]
        restart = row["restart"]
        failure = row["start"]["messages"][0]["failure"]
        if (
            not before["cluster"].isdecimal()
            or before["cluster"] != restart["cluster"]
            or before["fsync"] != "on"
            or before["fullPages"] != "on"
            or not 0 < before["started"] < restart["started"]
            or restart["prior"] == restart["current"]
            or min(restart["prior"], restart["current"], restart["backend"]) <= 1
            or restart["status"] != 137
            or restart["inRecovery"] is not False
            or restart["barrier"] != failure["barrier"]
            or restart["backend"] != failure["backend"]
        ):
            raise ValueError("Wrong cluster, postmaster exit or interrupted backend")
        start = wal_position(restart["redoStart"])
        end = wal_position(restart["redoEnd"])
        if before["checkpointRedo"] != restart[
            "redoStart"
        ] or not 0 < start < end < wal_position(restart["flushed"]):
            raise ValueError("Missing or inconsistent crash redo")
        if previous and (
            before["cluster"] != previous["cluster"]
            or before["started"] != previous["started"]
            or restart["prior"] != previous["current"]
            or start < wal_position(previous["flushed"])
        ):
            raise ValueError("Discontinuous server restart history")
        previous = restart
        results[row["order"]]["redo"] = [restart["redoStart"], restart["redoEnd"]]
    if data["retained"] != {row["order"]: row["final"] for row in data["cases"]}:
        raise ValueError("Earlier order changed after a later crash")
