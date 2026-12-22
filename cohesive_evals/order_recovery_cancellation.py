"""Check cancellation against an independent provider ledger and persisted SDK evidence."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    """Specify the payment decision point and optional interruption after a correction."""

    charged_before: bool = False
    queued: bool = False
    lost_reply: bool = False
    refused: bool = False
    crash: str | None = None


CASES = {
    "early": Scenario(),
    "lost": Scenario(charged_before=True, lost_reply=True),
    "refused": Scenario(refused=True),
    "queued": Scenario(charged_before=True, queued=True),
    "crash-revoke": Scenario(crash="revoke"),
    "crash-release": Scenario(crash="release"),
}


def expected_ledger(order, case, original, successor):
    """List exact calls, receipt payloads and effects in provider order, including any lookup."""
    worker = original
    events = []

    def call(action, payload, *, lookup=False):
        """Record the only caller authorized at this point in the schedule."""
        events.append(
            {
                "action": action,
                "worker": str(worker),
                "payload": payload,
                "lookup": lookup,
            }
        )

    def event(action):
        """Mark a provider decision or the worker's durable cancellation acknowledgement."""
        events.append({"action": action})

    call("reserve", order)
    event("applied-reserve")
    call("authorize", order)
    if case.charged_before:
        event("applied-authorize")
    event("cancel")
    if case.refused:
        event("declined")
    elif case.lost_reply:
        event("timeout")
        call("authorize", order, lookup=True)
    elif not case.charged_before:
        event("applied-authorize")

    for action, forward in (("revoke", "authorize"), ("release", "reserve")):
        if action == "revoke" and case.refused:
            continue
        receipt = f"{order}/{forward}"
        call(action, receipt)
        event("applied-" + action)
        if action == case.crash:
            worker = successor
            call(action, receipt, lookup=True)
    return events


def check_admission(admission, case):
    """Require one applied cancellation, exact command replay and the correct pending request."""
    if (
        admission["decision"] != "Applied"
        or admission["duplicate"] != "Replayed"
        or not 0 < admission["prior"] < admission["revision"] == admission["stored"]
        or admission["mode"] != "Cancelling"
        or admission["phase"] != "Compensating"
        or admission["queued"] != int(case.queued)
        or admission["payment"] != ("Dispositioned" if case.queued else "Dispatched")
        or admission["pending"] != ["revoke" if case.queued else "authorize"]
    ):
        raise ValueError("Unexpected cancellation boundary or duplicate command")


def check_crash(row, case):
    """Prove the provider completed the correction before the worker lost its lease."""
    crash = case.crash
    start, cut, recovery = row["start"], row["cut"], row["recovery"]
    operations = {"reserve": "Dispositioned", "authorize": "Dispositioned"}
    if crash == "release":
        operations["revoke"] = "Dispositioned"
    operations[crash] = "Dispatched"
    if (
        start["exit"] != 79
        or start["messages"][1] != {"action": crash, "body": f"{row['order']}/{crash}"}
        or cut["mode"] != "Cancelling"
        or cut["phase"] != "Compensating"
        or cut["terminal"] != "None"
        or cut["operations"] != operations
        or recovery is None
        or recovery["exit"] != 0
        or len(recovery["messages"]) != 1
        or row["final"]["fence"] != cut["fence"] + 1
        or row["final"]["revision"] <= cut["revision"]
    ):
        raise ValueError("Invalid interruption or recovery checkpoint")


def check_terminal(order, case, result, final):
    """Require the cancellation trace, consumed replies and exact compensation evidence."""
    actions = ["reserve", "authorize", "release"]
    if not case.refused:
        actions.append("revoke")
    lookup = "authorize" if case.lost_reply else case.crash
    operations = {
        action: {
            "status": "Dispositioned",
            "attempts": 1,
            "lookups": int(action == lookup),
        }
        for action in actions
    }
    steps = [f"{case.crash}/ReconciliationRequired"] if case.crash else []
    if (
        result["steps"] != [*steps, "Applied"]
        or result["operations"] != operations
        or final["operations"] != dict.fromkeys(actions, "Dispositioned")
        or result["mode"] != "Cancelled"
        or final["mode"] != "Cancelled"
        or result["terminal"] != "Cancelled"
        or final["terminal"] != "Cancelled"
        or result["phase"] != "Acknowledged"
        or final["phase"] != "Acknowledged"
        or result["command"] != "cancel/" + order
        or result["intervention"] is not False
        or result["bound"] is not True
        or result["trace"] != "TerminalReached"
        or result["activations"] != len(actions) + 2 - int(case.queued)
        or result["replies"] != len(actions)
        or result["consumed"] != len(actions)
    ):
        raise ValueError("Incomplete terminal cancellation evidence")

    expected = {}
    for forward, correction in (("reserve", "release"), ("authorize", "revoke")):
        undo = correction in actions
        expected[forward] = {
            "forward": "Confirmed" if undo else "Refused",
            "trigger": "Cancellation" if undo else "None",
            "status": "Compensated" if undo else "NotEligible",
            "correction": correction if undo else None,
            "receipt": "Confirmed" if undo else None,
        }
    if result["effects"] != expected:
        raise ValueError("Incorrect compensation evidence")


def check_case(row):
    """Cross-check the owning process, crash boundary, provider ledger and fresh replay."""
    order = row["order"]
    case = CASES[order]
    start, cut, recovery = row["start"], row["cut"], row["recovery"]
    final, replay = row["final"], row["replay"]
    if len(start["messages"]) != 2:
        raise ValueError("Missing cancellation or completion record")
    admission = start["messages"][0]
    check_admission(admission, case)
    if case.crash:
        check_crash(row, case)
    elif recovery is not None or start["exit"] != 0 or cut != final:
        raise ValueError("Unexpected second worker or mutation")
    owner = recovery or start
    if (
        len({start["worker"], owner["worker"], replay["worker"]})
        != 2 + int(bool(case.crash))
        or cut["owner"] != f"worker-{start['worker']}"
        or cut["fence"] != 1
        or cut["revision"] <= admission["stored"]
        or final["owner"] != f"worker-{owner['worker']}"
    ):
        raise ValueError("Incorrect cancellation ownership")
    if row["ledger"] != expected_ledger(order, case, start["worker"], owner["worker"]):
        raise ValueError("Unexpected service order, effect or receipt")
    result = owner["messages"][-1]
    check_terminal(order, case, result, final)
    if (
        replay["exit"] != 0
        or replay["messages"] != [{**result, "steps": ["Replayed"]}]
        or row["after"] != final
    ):
        raise ValueError("Replay changed the cancelled order")
    return {
        "terminal": result["terminal"],
        "activations": result["activations"],
        "replies": result["consumed"],
        "recovered": case.crash,
        "lookups": [name for name, op in result["operations"].items() if op["lookups"]],
        "effects": [
            item["action"][8:]
            for item in row["ledger"]
            if item["action"].startswith("applied-")
        ],
    }


def checked_trial(data, index, cases, *, check=check_case):
    """Verify each cancellation scenario exactly once at the expected rotation."""
    if (
        data["trial"] != index
        or data["count"] != len(cases)
        or data["delayMs"] != 10
        or data["strategies"] != list(cases)
        or tuple(row["order"] for row in data["cases"]) != cases[index:] + cases[:index]
    ):
        raise ValueError("Wrong cancellation schedule")
    return {row["order"]: check(row) for row in data["cases"]}
