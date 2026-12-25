"""Verify host quarantine across missing acknowledgements and repeated database rollback."""

from cohesive_evals.order_recovery_claim import Case, check_provider
from cohesive_evals.order_recovery_commit_loss import (
    check_lag,
    check_retained,
    check_server_chain,
    check_snapshot,
)
from cohesive_evals.order_recovery_dispatch import check_missing_writes
from cohesive_evals.order_recovery_reference import check_completion

# Keep the fault schedule independent of the native driver.
CASES = ("before", "after", "stale", "reapply", "unpaid")
REPEATED = {"stale", "reapply", "unpaid"}


def check_held(order, snapshot, worker, fence, revision, *, marked):
    """Check an unconsumed payment, including whether the recovery marker survived."""
    check_snapshot(
        order,
        snapshot,
        worker,
        fence,
        payment="ReconciliationRequired" if marked else "Pending",
        payment_attempts=int(marked),
        terminal=False,
    )
    if (
        snapshot["revision"] != revision
        or snapshot["failureCode"] != ("operation.historyLost" if marked else None)
        or snapshot["phase"] != ("HistoryLoss" if marked else None)
        or snapshot["dispatched"] is not False
        or any(snapshot[k] is not None for k in ("unresolved", "recovery", "receipt"))
    ):
        raise ValueError("Wrong marker revision or premature payment evidence")


def host_message(worker, exit_code=0):
    """Require one host report and the expected clean exit or SIGKILL."""
    if worker["exit"] != exit_code or len(worker["messages"]) != 1:
        raise ValueError("Wrong recovery host exit or output")
    return worker["messages"][0]


def check_installer(row, operation, timeline):
    """Distinguish a missing commit, missing acknowledgement and a lost confirmed commit."""
    order = row["order"]
    installer = row["installer"]
    before = order == "before"
    check_held(
        order,
        row["installed"],
        installer["worker"],
        2,
        15 if before else 16,
        marked=not before,
    )
    if order not in REPEATED:
        report = host_message(installer, 137)
        if (
            report["boundary"] != order
            or report["prior"] != 15
            or not report["commit"].startswith("operation-ledger-commit/")
            or any(
                row[k] is not None
                for k in ("secondBefore", "secondLag", "secondReplica")
            )
            or row["restored"] != row["installed"]
        ):
            raise ValueError("Wrong host crash boundary or surviving checkpoint")
        return None

    report = host_message(installer)
    if (
        report["operation"] != operation
        or report["timeline"] != timeline
        or report["confirmed"] is not None
        or report["installed"] != "Applied"
        or report["revision"] != 16
        or row["secondReplica"] != row["restored"]
    ):
        raise ValueError("Missing local confirmation or inconsistent second promotion")
    check_held(order, row["restored"], installer["worker"], 2, 15, marked=False)
    return {"split": report["split"]}


def check_gate(row, operation, timeline, prior):
    """Prove a real worker was refused before repair and remained outside the store."""
    order = row["order"]
    decision = {"operation": operation, "timeline": timeline, "confirmed": prior}
    if (
        host_message(row["denied"]) != {**decision, "allowed": False}
        or row["restored"] != row["held"]
        or row["initial"] != row["atRelease"]
    ):
        raise ValueError("Recovery quarantine failed")
    if order == "stale":
        if row["repair"] is not None or row["released"] != row["held"]:
            raise ValueError("Stale confirmation control was repaired")
        return {**decision, "allowed": True}

    repair = row["repair"]
    # If the marker survived, ownership changes but replay writes no second marker.
    if not repair or host_message(repair) != {
        **decision,
        "installed": "Replayed" if order == "after" else "Applied",
        "revision": 17,
        "split": None,
    }:
        raise ValueError("Replacement host did not confirm the correct timeline")
    check_held(order, row["released"], repair["worker"], 3, 17, marked=True)
    return {**decision, "confirmed": timeline, "allowed": True}


def admitted(worker, gate):
    """Separate the checked host admission decision from the ordinary SDK runner report."""
    if len(worker["messages"]) != 2 or worker["messages"][0] != gate:
        raise ValueError("Worker used an incorrect recovery confirmation")
    return {**worker, "messages": worker["messages"][1:]}


def check_payment(row, gate, case):
    """Check the provider method, evidence, disposition and receipt replay after release."""
    order = row["order"]
    recovery = admitted(row["recovery"], gate)
    replay = admitted(row["replay"], gate) if row["replay"] else None
    check_completion({**row, "recovery": recovery, "replay": replay}, case.paid)
    if replay and any(replay["messages"][0][k] for k in ("Invocations", "Lookups")):
        raise ValueError("Terminal replay performed payment work")

    final = row["final"]
    check_snapshot(
        order,
        final,
        recovery["worker"],
        4 if case.reconcile else 3,
        payment=None if case.paid else "EscalationRequired",
        terminal=case.paid,
        lookup=case.reconcile,
    )
    if (
        final["revision"] <= row["released"]["revision"]
        or final["dispatched"] is not (not case.reconcile)
        or final["failureCode"] != ("operation.historyLost" if case.reconcile else None)
        or final["phase"] != ("HistoryLoss" if case.reconcile else None)
        or final["recovery"] != ("Reconcile" if case.reconcile and case.paid else None)
        or final["unresolved"] != (None if case.paid else "payment-http-404")
    ):
        raise ValueError("Wrong payment evidence after admission")

    report = recovery["messages"][0]
    methods = report["Lookups"] if case.reconcile else report["Invocations"]
    if len(methods) != 1:
        raise ValueError("Expected exactly one payment action after release")
    key = methods[0]["key"]
    submit = {"key": key, "ordinal": 1, "reconcileFirst": False}
    lookup = {
        "key": key,
        "ordinal": 1,
        "phase": "HistoryLoss",
        "evidence": row["local"]["receipt"] if case.paid else "payment-http-404",
    }
    if (
        not isinstance(key, str)
        or not key
        or row["evicted"] != (key if case.evicted else None)
        or row["start"]["messages"][0]["Invocations"] != ([submit] if case.paid else [])
        or report["Lookups"] != ([lookup] if case.reconcile else [])
        or report["Invocations"] != ([] if case.reconcile else [submit])
    ):
        raise ValueError("Unexpected payment action, key or receipt")


def policy(order):
    """Only the stale-confirmation control intentionally permits a second submission."""
    paid = order != "unpaid"
    return Case(paid=paid, evicted=paid, reconcile=order != "stale")


def check_case(row):
    """Verify all PostgreSQL cuts and the recovery handoff for one order."""
    order = row["order"]
    case = policy(order)
    actors = ("start", "installer", "denied", "repair", "recovery", "replay")
    workers = [row[k]["worker"] for k in actors if row[k]]
    if len(set(workers)) != len(workers):
        raise ValueError("Expected distinct worker processes")
    operation = row["cut"]["operation"]
    cuts = ("local", "installed", "restored", "released", "final")
    if not operation or any(row[k]["operation"] != operation for k in cuts):
        raise ValueError("Request identity changed across recovery")
    writes = ["Claimed"]
    if case.paid:
        writes.extend(["Claimed", "Dispatched", "acquire", "renew", "Acknowledged"])
    split = check_missing_writes(row, writes)
    start = row["start"]["worker"]
    check_snapshot(
        order,
        row["local"],
        start,
        1,
        payment="Acknowledged" if case.paid else "Claimed",
        terminal=False,
    )
    if row["local"]["dispatched"] is not case.paid:
        raise ValueError("Wrong original payment dispatch")
    check_held(order, row["cut"], start, 1, 14, marked=False)
    first = row["lag"]["timeline"]
    second = check_installer(row, operation, first)
    timeline = row["secondLag"]["timeline"] if second else first
    gate = check_gate(row, operation, timeline, first if second else None)
    check_payment(row, gate, case)
    return {
        "first": {"split": split},
        "second": second,
        "installedRevision": row["installed"]["revision"],
        "restoredRevision": row["restored"]["revision"],
        "repair": host_message(row["repair"])["installed"] if row["repair"] else None,
        "payment": row["final"]["operations"]["authorize"]["status"],
    }


def promotions(data, results):
    """Interleave the extra promotions with the original claim-loss events."""
    for row in data["cases"]:
        result = results[row["order"]]
        for before, event, key in (
            ("before", "lag", "first"),
            ("secondBefore", "secondLag", "second"),
        ):
            if result[key] is not None:
                yield (
                    row[before],
                    row[event],
                    (row[event]["controller"], "disconnected"),
                    result[key],
                )


def check_history(data, results):
    """Bind sequential promotions and all simulated charges to independent observations."""
    check_server_chain(promotions(data, results), check_lag)
    check_retained(data)
    effects = []
    keys = set()
    for row in data["cases"]:
        order = row["order"]
        case = policy(order)
        method = "Lookups" if case.reconcile else "Invocations"
        key = row["recovery"]["messages"][1][method][0]["key"]
        check_provider(row, results[order], effects, keys, case, key, lookups=1)
    if effects != data["effects"]:
        raise ValueError("Provider effects disagree with observed requests")
