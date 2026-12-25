"""Verify payment recovery from an independent provider index after dispatch and key loss."""

from cohesive_evals.order_recovery_commit_loss import (
    check_lag,
    check_server_history,
    check_snapshot,
    check_worker,
    lag_signal,
)
from cohesive_evals.order_recovery_dispatch import PaymentCase, check_writes

RESPONSES = {"visible": (200,), "delayed": (404, 200), "offline": (503, 503)}
LOST = PaymentCase("Claimed", evicted=True)


def check_case(row):
    """Require either a proven receipt and terminal replay or a fenced, unresolved payment."""
    order = row["order"]
    statuses = RESPONSES[order]
    complete = statuses[-1] == 200
    split = check_writes(row, LOST)
    start, recovery = row["start"], row["recovery"]
    local, cut, final = (row[k] for k in ("local", "cut", "final"))
    check_snapshot(
        order, local, start["worker"], 1, payment="Acknowledged", terminal=False
    )
    check_snapshot(
        order, cut, start["worker"], 1, payment=LOST.surviving_status, terminal=False
    )
    if (
        cut["receipt"] is not None
        or any(
            s[k] is not None
            for s in (local, cut)
            for k in ("failureCode", "unresolved")
        )
        or start["worker"] == recovery["worker"]
        or final["revision"] <= cut["revision"]
    ):
        raise ValueError("Wrong retained evidence or worker transfer")
    check_snapshot(
        order,
        final,
        recovery["worker"],
        2,
        payment=None if complete else "EscalationRequired",
        terminal=complete,
        lookup=len(statuses) == 2,
        payment_attempts=2,
    )
    expected_failure = None if statuses[0] == 200 else f"payment-http-{statuses[0]}"
    if (
        final["failureCode"] != expected_failure
        or final["unresolved"] != (None if complete else f"payment-http-{statuses[-1]}")
        or final["receipt"] != (local["receipt"] if complete else None)
    ):
        raise ValueError("Wrong stored payment receipt or lookup failure")
    check_completion(row, complete)
    initial = ["reserve", "applied-reserve", "authorize", "applied-authorize"]
    expected = initial + [f"reference-{status}" for status in statuses]
    if complete:
        expected.extend(["book", "applied-book"])
    if (
        row["initial"] != initial
        or row["completed"] != expected
        or row["ledger"] != expected
    ):
        raise ValueError("Wrong call order or additional provider submission")
    return {
        "split": split,
        "localRevision": local["revision"],
        "promotedRevision": cut["revision"],
        "terminal": final["terminal"],
        "payment": final["operations"]["authorize"]["status"],
        "receipt": final["receipt"],
        "unresolved": final["unresolved"],
    }


def check_completion(row, complete):
    """Verify worker outcomes and persisted rereads for completed and escalated payments."""
    start, recovery, replay = (row[k] for k in ("start", "recovery", "replay"))
    final = row["final"]
    steps = ["Applied"] if complete else ["Unsupported"]
    if (
        check_worker(recovery, steps, final["revision"]) is not None
        or recovery["messages"][0]["terminal"] != final["terminal"]
        or row["after"] != final
    ):
        raise ValueError("Recovery report or reread disagrees with stored order")
    if complete:
        if (
            replay is None
            or replay["worker"] in (start["worker"], recovery["worker"])
            or check_worker(replay, ["Replayed"], final["revision"]) is not None
            or replay["messages"][0]["terminal"] != "Completed"
        ):
            raise ValueError("Missing terminal replay")
    elif replay is not None:
        raise ValueError("Unresolved payment reported terminal replay")


def check_history(data, results):
    """Bind each keyless GET and stored receipt to the original payment in the effect ledger."""
    check_server_history(
        data, results, event="lag", verify=check_lag, signal=lag_signal
    )
    effects = []
    keys = set()
    for row in data["cases"]:
        order = row["order"]
        reference = f"shop-1-{order}-authorization"
        statuses = RESPONSES[order]
        complete = statuses[-1] == 200
        requests = row["requests"]
        if len(requests) != 2 + len(statuses) + int(complete):
            raise ValueError("Unexpected provider request count")
        auth = requests[1]
        if row["evicted"] != auth["key"]:
            raise ValueError("Wrong provider key evicted")
        for call, action in zip(
            requests[:2] + (requests[-1:] if complete else []),
            ["reserve", "authorize"] + (["book"] if complete else []),
            strict=True,
        ):
            effects.append(f"{order}/{action}")
            key = call["key"]
            if (
                not isinstance(key, str)
                or not key
                or key in keys
                or call["method"] != "POST"
                or call["action"] != action
                or call["hit"] is not False
                or type(call["effect"]) is not int
                or call["effect"] != len(effects)
            ):
                raise ValueError("Wrong original effect, key or booking")
            keys.add(key)
        receipt = f"{reference}#{auth['effect']}"
        if row["local"]["receipt"] != receipt:
            raise ValueError("Receipt does not identify the original payment")
        reads = requests[2 : 2 + len(statuses)]
        for call, status in zip(reads, statuses, strict=True):
            if (
                call
                != {
                    "method": "GET",
                    "reference": reference,
                    "status": status,
                    "receipt": receipt if status == 200 else None,
                    "key": "",
                    "keyPresent": False,
                }
                or call["keyPresent"] is not False
            ):
                raise ValueError("Invalid reference lookup or retained provider key")
        results[order].update(
            paymentPosts=sum(c.get("action") == "authorize" for c in requests),
            lookupResponses=[r["status"] for r in reads],
            charges=effects.count(f"{order}/authorize"),
        )
    if data["effects"] != effects:
        raise ValueError("Provider effects disagree with payment observations")
