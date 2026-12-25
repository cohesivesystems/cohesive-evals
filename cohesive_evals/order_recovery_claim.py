"""Check lost first claims against independent payment requests, charges and receipts."""

from dataclasses import dataclass

from cohesive_evals.order_recovery_commit_loss import (
    check_lag,
    check_server_history,
    check_snapshot,
    lag_signal,
)
from cohesive_evals.order_recovery_dispatch import check_missing_writes
from cohesive_evals.order_recovery_reference import check_completion


@dataclass(frozen=True)
class Case:
    """Fix the original payment, key eviction and recovery policy independently of the worker."""

    paid: bool
    evicted: bool
    reconcile: bool


CASES = {
    "retained": Case(paid=True, evicted=False, reconcile=False),
    "evicted": Case(paid=True, evicted=True, reconcile=False),
    "guarded": Case(paid=True, evicted=True, reconcile=True),
    "unpaid": Case(paid=False, evicted=False, reconcile=True),
}


def check_case(row, *, sdk_guard=False):
    """Establish zero surviving attempts, then check the new invocation and final state."""
    order = row["order"]
    case = CASES[order]
    interrupted = sdk_guard and case.reconcile
    writes = ["Claimed"]
    if case.paid:
        writes.extend(["Claimed", "Dispatched", "acquire", "renew", "Acknowledged"])
    split = check_missing_writes(row, writes)
    start, recovery = row["start"], row["recovery"]
    local, cut, final = (row[k] for k in ("local", "cut", "final"))
    check_snapshot(
        order,
        local,
        start["worker"],
        1,
        payment="Acknowledged" if case.paid else "Claimed",
        terminal=False,
    )
    check_snapshot(
        order,
        cut,
        start["worker"],
        1,
        payment="Pending",
        terminal=False,
        payment_attempts=0,
    )
    check_snapshot(
        order,
        final,
        recovery["worker"],
        3 if interrupted else 2,
        payment=None if case.paid else "EscalationRequired",
        terminal=case.paid,
        lookup=interrupted or not case.paid,
    )
    if start["worker"] == recovery["worker"] or final["revision"] <= cut["revision"]:
        raise ValueError("Missing transfer of payment responsibility")
    if (
        any(
            s[k] is not None
            for s in (local, cut)
            for k in ("failureCode", "unresolved")
        )
        or cut["receipt"] is not None
    ):
        raise ValueError("Unexpected payment evidence before recovery")
    failure = None if case.paid else "payment-http-404"
    code = "operation.historyLost" if interrupted else failure
    if final["failureCode"] != code or final["unresolved"] != failure:
        raise ValueError("Wrong evidence for unresolved payment")

    if sdk_guard:
        check_guard(row, case)
    check_completion(row, case.paid)
    result = {
        "split": split,
        "localRevision": local["revision"],
        "promotedRevision": cut["revision"],
        "survivingAttempts": cut["operations"]["authorize"]["attempts"],
        "payment": final["operations"]["authorize"]["status"],
        "terminal": final["terminal"],
    }
    if interrupted:
        result["guardRevision"] = row["interrupted"]["messages"][0]["revision"]
        result["postCrashRevision"] = row["marked"]["revision"]
        result["replacementFence"] = final["fence"]
        return result

    original = start["messages"][0]["Invocations"]
    resumed = recovery["messages"][0]["Invocations"]
    if (
        len(resumed) != 1
        or not isinstance(resumed[0]["key"], str)
        or not resumed[0]["key"]
    ):
        raise ValueError("Missing recovery invocation")
    key = resumed[0]["key"]
    first = {"key": key, "ordinal": 1, "reconcileFirst": False}
    if (
        original != ([first] if case.paid else [])
        or resumed != [{**first, "reconcileFirst": case.reconcile}]
        or (case.paid and row["replay"]["messages"][0]["Invocations"])
        or row["evicted"] != (key if case.evicted else None)
    ):
        raise ValueError(
            "Wrong invocation ordinal, host policy, payment key or eviction"
        )
    return {
        **result,
        "recoveryOrdinal": resumed[0]["ordinal"],
        "reconcileFirst": resumed[0]["reconcileFirst"],
    }


def check_guard(row, case):
    """Check the worker death between provider response and recording its observation."""
    report = row["recovery"]["messages"][0]
    local, cut, final = (row[key] for key in ("local", "cut", "final"))
    if (
        local["dispatched"] is not case.paid
        or cut["dispatched"] is not False
        or any(s[k] is not None for s in (local, cut) for k in ("phase", "recovery"))
    ):
        raise ValueError("Incorrect pre-promotion dispatch evidence")
    if case.paid and row["replay"] is not None:
        replay = row["replay"]["messages"][0]
        if replay["Lookups"] or replay["Invocations"]:
            raise ValueError("Terminal replay performed payment work")
    crash, marked = row["interrupted"], row["marked"]
    if not case.reconcile:
        if (
            crash is not None
            or marked is not None
            or row["atCrash"] != row["initial"]
            or report["Lookups"]
            or final["dispatched"] is not True
            or final["phase"] is not None
            or final["recovery"] is not None
        ):
            raise ValueError("Unexpected recovery in ordinary control")
        return

    if not crash or not marked or (case.paid and not row["replay"]):
        raise ValueError("Missing interrupted worker, checkpoint or replay")
    workers = {row[name]["worker"] for name in ("start", "recovery", "interrupted")}
    if (
        crash["exit"] != 137
        or len(crash["messages"]) != 2
        or len(workers) != 3
        or (case.paid and row["replay"]["worker"] in workers)
    ):
        raise ValueError("Missing interrupted worker or distinct replacement")
    check_snapshot(
        row["order"],
        marked,
        crash["worker"],
        2,
        payment="ReconciliationRequired",
        terminal=False,
    )
    mark, interrupted = crash["messages"]
    # Takeover and the guard commit each advance the revision. Entering
    # reconciliation renews the worker lease before the first provider GET.
    if (
        mark != {"marked": "ReconciliationRequired", "revision": cut["revision"] + 2}
        or marked["revision"] != mark["revision"] + 1
        or final["revision"] <= marked["revision"]
        or marked["failureCode"] != "operation.historyLost"
        or any(marked[k] is not None for k in ("receipt", "unresolved", "recovery"))
        or any(
            s["dispatched"] is not False or s["phase"] != "HistoryLoss"
            for s in (marked, final)
        )
        or final["recovery"] != ("Reconcile" if case.paid else None)
    ):
        raise ValueError("Invalid recovery checkpoint or invented dispatch")

    lookup = interrupted["lookup"]
    key = lookup["key"]
    evidence = local["receipt"] if case.paid else "payment-http-404"
    event = "reference-200" if case.paid else "reference-404"
    first = {"ordinal": 1, "key": key, "reconcileFirst": False}
    if (
        not isinstance(key, str)
        or not key
        or row["start"]["messages"][0]["Invocations"] != ([first] if case.paid else [])
        or row["evicted"] != (key if case.evicted else None)
        or row["atCrash"] != [*row["initial"], event]
        or lookup
        != {"key": key, "ordinal": 1, "phase": "HistoryLoss", "evidence": evidence}
        or report["Lookups"] != [lookup]
        or interrupted["Invocations"]
        or report["Invocations"]
    ):
        raise ValueError(
            "Recovery workers must repeat only the original reference lookup"
        )


def check_history(data, results, *, sdk_guard=False):
    """Reconstruct the provider ledger in order, including any repeated charge."""
    check_server_history(
        data, results, event="lag", verify=check_lag, signal=lag_signal
    )
    effects = []
    keys = set()
    for row in data["cases"]:
        order = row["order"]
        case = CASES[order]
        interrupted = sdk_guard and case.reconcile
        method = "Lookups" if interrupted else "Invocations"
        payment_key = row["recovery"]["messages"][0][method][0]["key"]
        lookups = 2 if interrupted or not case.paid else 1
        check_provider(row, results[order], effects, keys, case, payment_key, lookups)
    if effects != data["effects"]:
        raise ValueError("Provider effects disagree with observed requests")


def check_provider(row, result, effects, keys, case, payment_key, lookups):
    """Check one order against the independent sequence of charge IDs and used keys."""
    order = row["order"]
    reference = f"shop-1-{order}-authorization"
    calls = row["requests"]
    history = []
    observed = iter(calls)

    def post(action, *, prior=None):
        """Validate a new effect or a provider hit on the original payment key."""
        call = next(observed)
        key = call.get("key")
        if action == "authorize" and key != payment_key:
            raise ValueError("HTTP payment key differs from the SDK invocation")
        if (
            not isinstance(key, str)
            or not key
            or (key in keys and action != "authorize")
        ):
            raise ValueError("Invalid provider key")
        history.append(action)
        if prior is None:
            effects.append(f"{order}/{action}")
            history.append("applied-" + action)
        effect = prior if prior is not None else len(effects)
        if (
            call["method"] != "POST"
            or call["action"] != action
            or call["hit"] is not (prior is not None)
            or type(call["effect"]) is not int
            or call["effect"] != effect
        ):
            raise ValueError("Wrong provider submission, key hit or charge identity")
        keys.add(key)
        return effect

    # Reserve, optional original payment and booking, then lookup(s) or one retry.
    expected_calls = 1 + 2 * int(case.paid) + (lookups if case.reconcile else 1)
    if len(calls) != expected_calls or payment_key in keys:
        raise ValueError("Wrong request count or reused payment key")
    post("reserve")
    if payment_key in keys:
        raise ValueError("Reservation reused the payment key")
    original = post("authorize") if case.paid else None
    receipt = f"{reference}#{original}" if case.paid else None
    if row["initial"] != history or row["local"]["receipt"] != receipt:
        raise ValueError("Wrong original submission or local receipt")
    if case.reconcile:
        status = 200 if case.paid else 404
        for _ in range(lookups):
            if next(observed) != {
                "method": "GET",
                "reference": reference,
                "status": status,
                "receipt": receipt,
                "key": "",
                "keyPresent": False,
            }:
                raise ValueError(
                    "Recovery lookup used the wrong key, reference or receipt"
                )
            history.append(f"reference-{status}")
    else:
        effect = post("authorize", prior=None if case.evicted else original)
        receipt = f"{reference}#{effect}"
    if case.paid:
        post("book")
    if (
        row["final"]["receipt"] != receipt
        or row["completed"] != history
        or row["ledger"] != history
    ):
        raise ValueError("Wrong final receipt, booking or replay history")
    result.update(
        paymentPosts=history.count("authorize"),
        charges=history.count("applied-authorize"),
        referenceReads=sum(event.startswith("reference-") for event in history),
    )
