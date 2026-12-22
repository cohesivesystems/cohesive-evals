"""Verify PostgreSQL checkpoint ambiguity against independent snapshots and provider calls."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    """Describe the interrupted write and whether reconnection is permitted."""

    checkpoint: str
    committed: bool
    reconnect: bool = False


CASES = {
    "brief-before": Scenario("payment", committed=False, reconnect=True),
    "brief-after": Scenario("payment", committed=True, reconnect=True),
    "payment-before": Scenario("payment", committed=False),
    "payment-after": Scenario("payment", committed=True),
    "finish-before": Scenario("finish", committed=False),
    "finish-after": Scenario("finish", committed=True),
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
    # The blocked pre-commit backend reports administrative termination. During
    # SyncRep the server can close the socket without returning a SQLSTATE.
    if case.committed:
        barrier, first, retry = "SyncRep", "disconnect", "Replayed"
    else:
        barrier, first, retry = "advisory", "57P01", "Applied"
    attempts = [first, retry] if case.reconnect else [first, "55000", "55000"]
    if (
        failure["barrier"] != barrier
        or failure["attempts"] != attempts
        or failure["closed"] != (not case.reconnect)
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
    if (
        state["owner"] != f"worker-{owner}"
        or state["fence"] != fence
        or state["operations"] != operations
        or state["terminal"] != ("Completed" if terminal else "None")
        or state["trace"] != ("TerminalReached" if terminal else "WaitRegistered")
        or state["bound"] is not True
        or state["activations"] != consumed + 1
        or state["inbox"] != (1 if payment else 3)
        or state["consumed"] != consumed
    ):
        raise ValueError("Incomplete or inconsistent PostgreSQL checkpoint")


def check_case(row):
    """Prove atomic persistence, fenced restart and one provider effect per request."""
    order = row["order"]
    case = CASES[order]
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
    missing_payment = not case.reconnect and case.checkpoint == "payment"
    lookup = missing_payment and not case.committed
    if case.reconnect:
        check_worker(start, ["Applied"], cut["revision"])
        if cut["revision"] <= prior:
            raise ValueError("Retry did not advance the order")
    else:
        check_worker(start, ["CommitOutcomeUnknown"], prior)
        if cut["revision"] != prior + int(case.committed):
            raise ValueError("Expected exactly zero or one durable checkpoint change")
        status = None
        if missing_payment:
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
        row["initial"] != (payment if missing_payment else complete)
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
