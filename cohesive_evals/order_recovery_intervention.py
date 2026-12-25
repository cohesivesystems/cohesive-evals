"""Verify recovery from ambiguous corrections and refusal without trusting worker decisions."""

from dataclasses import dataclass

from cohesive_evals import order_recovery_cancellation as cancellation


@dataclass(frozen=True)
class Scenario:
    """Identify the affected correction and the provider's independent final decision."""

    target: str
    outage: bool
    refused: bool


CASES = {
    "deny-revoke": Scenario("revoke", outage=False, refused=True),
    "deny-release": Scenario("release", outage=False, refused=True),
    "hold-revoke": Scenario("revoke", outage=True, refused=False),
    "hold-release": Scenario("release", outage=True, refused=False),
    "hold-denial": Scenario("revoke", outage=True, refused=True),
}


def expected_ledger(row, case):
    """Predict every HTTP call, audit decision and effect, including their causal order."""
    order = row["order"]
    worker = row["start"]["worker"]
    events = []

    def call(action, payload, *, lookup=False):
        """Append an expected provider call from the current owner."""
        events.append(
            {
                "action": action,
                "payload": payload,
                "worker": str(worker),
                "lookup": lookup,
            }
        )

    call("reserve", order)
    events.append({"action": "applied-reserve"})
    call("authorize", order)
    events.extend([{"action": "cancel"}, {"action": "applied-authorize"}])
    for action, forward in (("revoke", "authorize"), ("release", "reserve")):
        receipt = f"{order}/{forward}"
        call(action, receipt)
        denied = case.refused and action == case.target
        events.append({"action": ("denied-" if denied else "applied-") + action})
        if case.outage and action == case.target:
            call(action, receipt, lookup=True)
            for probe in row["probes"]:
                events.append(
                    {
                        "action": "audit",
                        "code": 503,
                        "worker": str(probe["blocked"]["worker"]),
                    }
                )
            worker = row["recovery"]["worker"]
            events.append(
                {
                    "action": "audit",
                    "code": 409 if denied else 200,
                    "worker": str(worker),
                }
            )
        if denied:
            break
    return events


def check_decision(message, order, case, prior, *, replay):
    """Require one fenced admission, exact replay and rejection of conflicting evidence."""
    action = case.target
    revision = message["revision"]
    if (revision != prior if replay else revision <= prior) or message != {
        "action": action,
        "evidence": f"operator/{order}/{action}",
        "outcome": "declined" if case.refused else f"{order}/{action}",
        "bound": True,
        "prior": prior,
        "stale": "StaleFence",
        "initial": prior,
        "decision": "Replayed" if replay else "Applied",
        "revision": revision,
        "duplicate": "Replayed",
        "repeated": revision,
        "conflict": "IdentityConflict",
        "last": revision,
    }:
        raise ValueError("Invalid persisted operator decision or replay")
    return revision


def check_evidence(order, case, message, checkpoint, *, blocked):
    """Match the checkpoint, correction graph and consumed inbox to the provider scenario."""
    actions = ["reserve", "authorize", "revoke"]
    if case.target == "release" or not (blocked or case.refused):
        actions.append("release")
    operations = dict.fromkeys(actions, "Dispositioned")
    if blocked:
        operations[case.target] = "EscalationRequired"
        mode, terminal, phase, detail = "Cancelling", "None", "Compensating", None
    elif case.refused:
        mode, terminal, phase, detail = (
            "CancellationFailed",
            "Failed",
            "Failed",
            "review",
        )
    else:
        mode, terminal, phase, detail = (
            "Cancelled",
            "Cancelled",
            "Acknowledged",
            "cancelled",
        )
    state = {"mode": mode, "terminal": terminal, "phase": phase}
    if checkpoint["operations"] != operations or any(
        checkpoint[k] != v for k, v in state.items()
    ):
        raise ValueError("Unexpected persisted compensation state")

    effects = {}
    for forward, action in (("authorize", "revoke"), ("reserve", "release")):
        if action not in actions:
            status, receipt = ("Eligible" if blocked else "NotEligible"), None
        elif action == case.target and blocked:
            status, receipt = "Unresolved", "Unresolved"
        elif action == case.target and case.refused:
            status, receipt = "InterventionRequired", "Refused"
        else:
            status, receipt = "Compensated", "Confirmed"
        effects[forward] = {
            "forward": "Confirmed",
            "trigger": "Cancellation" if receipt else "None",
            "correction": action if receipt else None,
            "status": status,
            "receipt": receipt,
        }
    replies = len(actions) - int(blocked)
    if message != {
        **state,
        "effects": effects,
        "detail": detail,
        "steps": ["Unsupported" if blocked else "Applied"],
        "command": "cancel/" + order,
        "intervention": blocked or case.refused,
        "bound": True,
        "trace": "WaitRegistered" if blocked else "TerminalReached",
        "activations": replies + 2,
        "replies": replies,
        "consumed": replies,
        "operations": {
            name: {
                "status": status,
                "attempts": 1,
                "lookups": int(case.outage and name == case.target),
            }
            for name, status in operations.items()
        },
    }:
        raise ValueError("Wrong intervention, receipt, lookup or trace evidence")


def check_case(row):
    """Reject early resolution, duplicate work, unsafe release and terminal mutations."""
    order = row["order"]
    case = CASES[order]
    start, cut, recovery = row["start"], row["cut"], row["recovery"]
    final, replay, probes = row["final"], row["replay"], row["probes"]
    admission, first = start["messages"]
    cancellation.check_admission(admission, cancellation.Scenario())
    if (
        cut["owner"] != f"worker-{start['worker']}"
        or cut["fence"] != 1
        or cut["revision"] <= admission["stored"]
        or len(probes) != (2 if case.outage else 0)
        or (recovery is not None) != case.outage
    ):
        raise ValueError("Wrong owner or number of outage probes")
    workers = [start, replay, *(p["blocked"] for p in probes)]
    if recovery:
        workers.append(recovery)
    if any(w["exit"] for w in workers) or len({w["worker"] for w in workers}) != len(
        workers
    ):
        raise ValueError("Missing clean, independent worker")
    if row["ledger"] != expected_ledger(row, case):
        raise ValueError(
            "Wrong provider sequence, duplicate correction or premature release"
        )

    elapsed = 0
    if case.outage:
        check_evidence(order, case, first, cut, blocked=True)
        for probe in probes:
            if (
                probe["elapsedMs"] - elapsed < 3000
                or probe["checkpoint"] != cut
                or probe["blocked"]["messages"] != [first]
            ):
                raise ValueError(
                    "Escalation changed while the provider was unavailable"
                )
            elapsed = probe["elapsedMs"]
        decision, result = recovery["messages"]
        committed = check_decision(decision, order, case, cut["revision"], replay=False)
        if (
            final["revision"] <= committed
            or final["owner"] != f"worker-{recovery['worker']}"
            or final["fence"] != cut["fence"] + 1
        ):
            raise ValueError("Missing fenced operator takeover")
        repeated, replayed = replay["messages"]
        check_decision(repeated, order, case, final["revision"], replay=True)
    else:
        if cut != final:
            raise ValueError("Changed a definitive refusal")
        result = first
        (replayed,) = replay["messages"]
    check_evidence(order, case, result, final, blocked=False)
    if row["after"] != final or replayed != {**result, "steps": ["Replayed"]}:
        raise ValueError("Terminal replay changed the outcome")
    return {
        "mode": final["mode"],
        "intervention": result["intervention"],
        "blockedMs": elapsed,
        "operatorDecision": decision["outcome"] if case.outage else None,
        "applied": [
            e["action"][8:] for e in row["ledger"] if e["action"].startswith("applied-")
        ],
    }
