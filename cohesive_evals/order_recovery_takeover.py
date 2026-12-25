"""Verify shipping worker ownership, payment recovery and cancellation across processes."""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from cohesive_evals import (
    order_isolation,
    order_recovery,
    order_recovery_cancellation,
    order_recovery_claim,
    order_recovery_commit_loss,
    order_recovery_dispatch,
    order_recovery_host,
    order_recovery_intervention,
    order_recovery_reference,
)
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS

SDK = "29d0490b2fc7da58cce97efdf3ce128659075834"
SCENARIOS = {"live": "clean", "paused": "lost", "absent": "retry"}
LEASE_TICKS = 30_000_000  # Three seconds in .NET TimeSpan ticks.


def check_snapshot(state, worker, fence, *, complete, pending="Dispatched"):
    """Require a valid lease and the expected payment and terminal state at this boundary."""
    if (
        state["owner"] != worker
        or state["fence"] != fence
        or state["revision"] <= 0
        or state["expires"] - state["renewed"] != LEASE_TICKS
        or state["terminal"] != ("Completed" if complete else "None")
        or state["payment"] != ("Dispositioned" if complete else pending)
    ):
        raise ValueError("Wrong ownership or checkpoint state")


def check_result(result, *paths, complete, attempts, reconciliations):
    """Check each recovery boundary and the evidence counts returned by this worker."""
    if result["steps"] not in paths:
        raise ValueError(f"Wrong worker outcome for {result['worker']}")
    if (
        result["terminal"] != ("Completed" if complete else "None")
        or result["activations"] != (4 if complete else 2)
        or result["replies"] != (3 if complete else 1)
        or result["attempts"] != attempts
        or result["reconciliations"] != reconciliations
    ):
        raise ValueError("Wrong activation or payment evidence")


def check_race(race, history, actors):
    """Reject double effects, premature takeover, stale writes and replay mutations."""
    name = race["order"]
    takeover = name != "live"
    retry = name == "absent"
    original, challenger, fresh = (
        race[key] for key in ("late", "replacement", "replay")
    )
    first, second = original["worker"], challenger["worker"]
    if len({first, second, fresh["worker"]}) != 3 or race["waitTicks"] <= LEASE_TICKS:
        raise ValueError("Incomplete ownership challenge")

    expected = [
        "reserve",
        "applied-reserve",
        *order_recovery.PAYMENTS[SCENARIOS[name]],
        "book",
        "applied-book",
    ]
    # Calls include both the reconciliation GET and each POST. Applied events
    # are separate ledger entries, so provider deduplication cannot hide a retry.
    dispatch = [first, first] + ([second] * (2 + int(retry)) if takeover else [first])
    if (
        history != expected
        or actors != dispatch
        or original["http"] <= 0
        or (challenger["http"] <= 0 if takeover else challenger["http"] != 0)
    ):
        raise ValueError("Incorrect service history or calling worker")

    before, held, contested, final = (
        race[key] for key in ("before", "held", "contested", "final")
    )
    fence = before["fence"]
    if fence <= 0:
        raise ValueError("Missing initial fence")
    for state in (before, held):
        check_snapshot(state, first, fence, complete=False)

    if takeover:
        if (
            before != held
            or contested["fence"] <= fence
            or contested["revision"] <= held["revision"]
        ):
            raise ValueError("Failed transfer of expired ownership")
        if contested != final:
            raise ValueError("Stale worker changed the committed order")
        check_snapshot(final, second, contested["fence"], complete=True)
        steps = ["Unsupported", "ReconciliationRequired"]
        if retry:
            steps.extend(["Unsupported", "RetryEligible"])
        steps.append("Applied")
    else:
        if (
            held["renewed"] <= before["renewed"]
            or held["revision"] <= before["revision"]
        ):
            raise ValueError("Missing live lease renewal")
        check_snapshot(contested, first, fence, complete=False)
        check_snapshot(final, first, fence, complete=True)
        if (
            contested["revision"] < held["revision"]
            or final["revision"] <= contested["revision"]
        ):
            raise ValueError("Wrong live revision order")
        steps = ["LeaseHeld"]

    evidence = {"attempts": 1 + int(retry), "reconciliations": int(takeover)}
    check_result(challenger, steps, complete=takeover, **evidence)
    check_result(
        original, ["StaleFence" if takeover else "Applied"], complete=True, **evidence
    )
    check_result(fresh, ["Replayed"], complete=True, **evidence)
    if fresh["http"] != 0 or race["after"] != final:
        raise ValueError("Terminal replay changed the order")
    return {
        "winner": "replacement" if takeover else "original",
        "fence": [fence, final["fence"]],
        "terminalRevision": final["revision"],
        **evidence,
    }


def check_cohort(order, contest, held, workers):
    """Prove four distinct workers contested one revision and observed one new fence."""
    entries = contest["attempts"]
    if len(entries) != 4:
        raise ValueError("Expected four contenders")
    winners = [entry for entry in entries if entry["claim"]["disposition"] == "Applied"]
    if len(winners) != 1:
        raise ValueError("Expected exactly one successful acquisition")
    winner = winners[0]
    fence = held["fence"] + 1
    for entry in entries:
        worker, ready, claim = entry["worker"], entry["ready"], entry["claim"]
        result = entry["outcome"]
        if (
            worker in workers
            or not worker
            or ready["owner"] != worker
            or result["worker"] != worker
            or ready["order"] != order
            or ready["revision"] != held["revision"]
        ):
            raise ValueError("Wrong contender identity or revision")
        workers.add(worker)
        released = contest["released"]
        if not (0 < ready["time"] <= released <= claim["begin"] < claim["end"]):
            raise ValueError("Invalid acquisition barrier")
        if claim["holder"] != winner["worker"] or claim["fence"] != fence:
            raise ValueError("Contenders disagree about ownership")
        if entry is not winner:
            if (
                entry["exit"] != 0
                or claim["disposition"] != "RevisionConflict"
                or result["http"]
            ):
                raise ValueError("Losing contender performed work")
            check_result(
                result,
                ["RevisionConflict"],
                complete=False,
                attempts=1,
                reconciliations=0,
            )

    # Linux Stopwatch uses the same monotonic clock across these processes.
    last_start = max(entry["claim"]["begin"] for entry in entries)
    first_end = min(entry["claim"]["end"] for entry in entries)
    if last_start >= first_end:
        raise ValueError("Acquisitions did not all overlap")
    saved = contest["saved"]
    if (
        saved["revision"] <= held["revision"]
        or saved["owner"] != winner["worker"]
        or saved["fence"] != fence
    ):
        raise ValueError("Winner did not retain the new fence")
    return winner


def check_interruption(order, winner, saved, retry):
    """Require a real exit after the lookup with no observation committed by that owner."""
    expected = {
        "lookup": 404 if retry else 200,
        "body": "" if retry else f"{order}/authorize",
    }
    if winner["exit"] != 78 or winner["outcome"] != {
        "worker": winner["worker"],
        **expected,
    }:
        raise ValueError("Missing crash after provider response")
    check_snapshot(
        saved,
        winner["worker"],
        saved["fence"],
        complete=False,
        pending="ReconciliationRequired",
    )
    if saved["lookups"] != 0 or saved["attempts"] != 1:
        raise ValueError("Interrupted observation was published")


def check_contenders(race, history, actors):
    """Check recovery across one or two ownership changes and the original worker's late return."""
    order = race["order"]
    retry = order.startswith("absent")
    crash = order.endswith("-crash")
    late, fresh = race["late"], race["replay"]
    workers = {late["worker"], fresh["worker"]}
    if len(workers) != 2 or len(race["rounds"]) != 1 + int(crash):
        raise ValueError("Incorrect worker generations")
    state = race["before"]
    check_snapshot(state, late["worker"], 1, complete=False)
    if state["lookups"] or state["attempts"] != 1:
        raise ValueError("Wrong initial payment state")

    expected_actors = [late["worker"], late["worker"]]
    for index, phase in enumerate(race["rounds"]):
        if phase["waitTicks"] <= LEASE_TICKS or phase["held"] != state:
            raise ValueError("Order changed during expiry wait")
        contest = phase["contest"]
        winner = check_cohort(order, contest, state, workers)
        state = contest["saved"]
        expected_actors.append(winner["worker"])  # One GET per winning worker.
        if crash and index == 0:
            check_interruption(order, winner, state, retry)

    # A restarted owner begins with an outstanding reconciliation. Only the
    # first owner needs to turn an expired dispatch into that pending state.
    steps = [] if crash else ["Unsupported", "ReconciliationRequired"]
    if retry:
        steps.extend(["Unsupported", "RetryEligible"])
    steps.append("Applied")
    if winner["exit"] or winner["outcome"]["http"] <= 0:
        raise ValueError("Missing final provider work")
    evidence = {"attempts": 1 + int(retry), "reconciliations": 1}
    check_result(winner["outcome"], steps, complete=True, **evidence)
    check_snapshot(state, winner["worker"], state["fence"], complete=True)
    if state["attempts"] != evidence["attempts"] or state["lookups"] != 1:
        raise ValueError("Wrong persisted payment history")
    # The old owner can lose during heartbeat validation (StaleFence) or
    # on reacquisition after HTTP returns (LeaseHeld). Neither may publish.
    check_result(late, ["StaleFence"], ["LeaseHeld"], complete=True, **evidence)
    check_result(fresh, ["Replayed"], complete=True, **evidence)
    if race["final"] != state or race["after"] != state or fresh["http"]:
        raise ValueError("Late return or replay mutated the order")

    reads = 1 + int(crash)
    lookup = "absent-authorize" if retry else "found-authorize"
    payment = ["authorize"] if retry else ["authorize", "applied-authorize"]
    payment.extend([lookup] * reads)
    if retry:
        payment.extend(["authorize", "applied-authorize"])
    expected_actors.extend([winner["worker"]] * (1 + int(retry)))
    if (
        history != ["reserve", "applied-reserve", *payment, "book", "applied-book"]
        or actors != expected_actors
    ):
        raise ValueError("Wrong provider history or actor")
    return {
        "contests": len(race["rounds"]),
        "originalDisposition": late["steps"][0],
        "finalFence": state["fence"],
        "providerLookups": reads,
        "paymentAttempts": state["attempts"],
        "committedReconciliations": state["lookups"],
    }


@dataclass(frozen=True)
class Study:
    """Bind each archive to its case rotation, overlays and independent assertions."""

    directory: str
    cases: tuple[str, ...]
    overlays: tuple[str, ...]
    verify: Callable
    source: str = "."
    sdk: str = SDK
    server_args: tuple[str, ...] = ()
    supervisor: str | None = None
    extra_promotions: int = 0

    def database_args(self, probe):
        """Pin the complete container command, including any crash supervisor."""
        if not self.supervisor:
            return self.server_args
        script = (probe / self.source / self.supervisor).read_text()
        # The first primary listens on 5432. Each promotion advances one port.
        script = script.replace(
            "@last_port@", str(5432 + len(self.cases) + self.extra_promotions)
        )
        return ("sh", "-ec", script, "shipping-restart", *self.server_args)

    def patches(self, probe):
        """Apply overlays in order to keep the existing driver and manifests pinned."""
        return tuple(probe / name / f"{name}.patch" for name in self.overlays)


def check_ownership(data, index, cases, *, check):
    """Require all cases exactly once in the prescribed process launch order."""
    cases = list(cases)
    if (
        data["trial"] != index
        or data["count"] != len(cases)
        or data["delayMs"] != 10
        or data["strategies"] != sorted(cases)
        or [race["order"] for race in data["races"]] != cases[index:] + cases[:index]
        or data["history"].keys() != set(cases)
        or data["actors"].keys() != set(cases)
        or data["effects"] != 3 * len(cases)
    ):
        raise ValueError("Wrong takeover schedule or effect count")
    rows = {}
    for race in data["races"]:
        name = race["order"]
        rows[name] = check(race, data["history"][name], data["actors"][name])
    return rows


def check_cases(data, index, cases, *, check, history=None):
    """Verify each shipping scenario exactly once at the expected rotation."""
    if (
        data["trial"] != index
        or data["count"] != len(cases)
        or data["delayMs"] != 10
        or data["strategies"] != list(cases)
        or tuple(row["order"] for row in data["cases"]) != cases[index:] + cases[:index]
    ):
        raise ValueError("Wrong shipping schedule")
    results = {row["order"]: check(row) for row in data["cases"]}
    if history is not None:
        history(data, results)
    return results


TAKEOVER = Study(
    "takeover",
    tuple(SCENARIOS),
    ("takeover",),
    partial(check_ownership, check=check_race),
)
CONTENDERS = Study(
    "contenders",
    ("paid", "absent", "paid-crash", "absent-crash"),
    ("takeover", "contenders"),
    partial(check_ownership, check=check_contenders),
)
CANCELLATION = Study(
    "cancellation",
    tuple(order_recovery_cancellation.CASES),
    ("cancellation",),
    partial(check_cases, check=order_recovery_cancellation.check_case),
    source="cancellation",
)
INTERVENTION = Study(
    "intervention",
    tuple(order_recovery_intervention.CASES),
    ("cancellation", "intervention"),
    partial(
        check_cases,
        check=order_recovery_intervention.check_case,
    ),
    source="intervention",
    sdk="412c063b8f1536a79d50bc2d0c69d216346e8fc8",
)
COMMIT_LOSS = Study(
    "commit-loss",
    tuple(order_recovery_commit_loss.CASES),
    ("commit-loss",),
    partial(check_cases, check=order_recovery_commit_loss.check_case),
    source="commit-loss",
    sdk="bfc103bf286a8ad7d444162c82a1a020337670cf",
    server_args=order_recovery_commit_loss.server_args(),
)


def server_crash_study(name, overlays, verify, standby):
    """Bind common commit cuts to a server recovery protocol and its WAL checks."""
    module = order_recovery_commit_loss
    return Study(
        name,
        tuple(module.RESTART_CASES),
        overlays,
        partial(
            check_cases,
            check=partial(module.check_case, scenarios=module.RESTART_CASES),
            history=partial(module.check_server_history, event=name, verify=verify),
        ),
        source=name,
        sdk=COMMIT_LOSS.sdk,
        server_args=module.server_args(standby),
        supervisor="supervisor.sh",
    )


RESTART = server_crash_study(
    "restart",
    ("commit-loss", "restart"),
    order_recovery_commit_loss.check_redo,
    "fixture_absent",
)
PROMOTION = server_crash_study(
    "promotion",
    (*RESTART.overlays, "promotion"),
    order_recovery_commit_loss.check_promotion,
    "shipping_standby",
)


LAG = Study(
    "lag",
    tuple(order_recovery_commit_loss.LAG_CASES),
    (*COMMIT_LOSS.overlays, "lag"),
    partial(
        check_cases,
        check=order_recovery_commit_loss.check_lag_case,
        history=partial(
            order_recovery_commit_loss.check_server_history,
            event="lag",
            verify=order_recovery_commit_loss.check_lag,
            signal=order_recovery_commit_loss.lag_signal,
        ),
    ),
    source="lag",
    sdk=COMMIT_LOSS.sdk,
    server_args=order_recovery_commit_loss.server_args(""),
    supervisor="supervisor.sh",
)


def lag_variant(name, parent, cases, check, history, *, sdk=None, extra_promotions=0):
    """Reuse the pinned standby and build inputs while extending the worker and assertions."""
    return Study(
        name,
        tuple(cases),
        (*parent.overlays, name),
        partial(check_cases, check=check, history=history),
        source=parent.source,
        sdk=sdk or parent.sdk,
        server_args=parent.server_args,
        supervisor=parent.supervisor,
        extra_promotions=extra_promotions,
    )


DISPATCH_LOSS = lag_variant(
    "dispatch-loss",
    LAG,
    order_recovery_dispatch.CASES,
    order_recovery_dispatch.check_case,
    order_recovery_dispatch.check_history,
)
PAYMENT_REFERENCE = lag_variant(
    "payment-reference",
    DISPATCH_LOSS,
    order_recovery_reference.RESPONSES,
    order_recovery_reference.check_case,
    order_recovery_reference.check_history,
)


CLAIM_LOSS = lag_variant(
    "claim-loss",
    PAYMENT_REFERENCE,
    order_recovery_claim.CASES,
    order_recovery_claim.check_case,
    order_recovery_claim.check_history,
)


SDK_GUARD = lag_variant(
    "sdk-guard",
    CLAIM_LOSS,
    order_recovery_claim.CASES,
    partial(order_recovery_claim.check_case, sdk_guard=True),
    partial(order_recovery_claim.check_history, sdk_guard=True),
    sdk="483707a7d289423c4c8f4ab392f11dfc2d586376",
)


HOST_RECOVERY = lag_variant(
    "host-recovery",
    SDK_GUARD,
    order_recovery_host.CASES,
    order_recovery_host.check_case,
    order_recovery_host.check_history,
    sdk="b06dd47884b7b28bb16bbe6db48a3ca23aab6fa9",
    extra_promotions=len(order_recovery_host.REPEATED),
)


def checked_trial(data, index, study=TAKEOVER):
    """Verify a full rotation with the assertions for the selected workload."""
    return study.verify(data, index, study.cases)


def summarize(probe, folder, study=TAKEOVER):
    """Validate native inputs, guest isolation and every order including CPU exclusions."""
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sdk"] != study.sdk
        or manifest.get("serverArgs", []) != list(study.database_args(probe))
        or "environment" in manifest
    ):
        raise ValueError("Unexpected shipping build or environment")
    trials = matrix.iter_verified_trials(
        folder, probe / study.source / "matrix", study.patches(probe), TRIALS
    )
    results = {}
    excluded = []
    end = 0
    for index, (name, data) in enumerate(trials):
        resources = order_isolation.verified(data["resources"], quiet=True)
        if resources["before"]["timeNs"] <= end:
            raise ValueError("Overlapping shipping trials")
        end = resources["after"]["timeNs"]
        results[name] = checked_trial(data, index, study)
        if index == 0:
            for token, slot, rejected in order_recovery.excluded_inputs(folder, data):
                checked_trial(rejected, slot, study)
                excluded.append(token)
    return {"trials": results, "excluded": excluded}


def replay(probe, study=TAKEOVER):
    """Fail when the committed summary differs from the verified provider evidence."""
    folder = probe / study.directory
    report = summarize(probe, folder, study)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale shipping recovery report")
    return report


def main():
    """Replay the archive by default, or collect on the dedicated Linux guest."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    parser.set_defaults(study=TAKEOVER)
    studies = parser.add_mutually_exclusive_group()
    studies.add_argument(
        "--host-recovery",
        dest="study",
        action="store_const",
        const=HOST_RECOVERY,
        help="Crash the recovery host or lose a confirmed guard on a second promotion",
    )
    studies.add_argument(
        "--sdk-guard",
        dest="study",
        action="store_const",
        const=SDK_GUARD,
        help="Kill the recovery worker after payment lookup and resume from the SDK marker",
    )
    studies.add_argument(
        "--claim-loss",
        dest="study",
        action="store_const",
        const=CLAIM_LOSS,
        help="Compare payment retries with host-directed reconciliation after losing a claim",
    )
    studies.add_argument(
        "--payment-reference",
        dest="study",
        action="store_const",
        const=PAYMENT_REFERENCE,
        help="Recover a lost charge receipt through an independent business reference",
    )
    studies.add_argument(
        "--dispatch-loss",
        dest="study",
        action="store_const",
        const=DISPATCH_LOSS,
        help="Compare lost payment dispatch with retained and evicted provider keys",
    )
    studies.add_argument(
        "--lag",
        dest="study",
        action="store_const",
        const=LAG,
        help="Promote an asynchronous standby missing one acknowledged checkpoint",
    )
    studies.add_argument(
        "--promotion",
        dest="study",
        action="store_const",
        const=PROMOTION,
        help="Fail the primary during a checkpoint and promote a physical standby",
    )
    studies.add_argument(
        "--restart",
        dest="study",
        action="store_const",
        const=RESTART,
        help="Crash and restart PostgreSQL during checkpoint persistence",
    )
    studies.add_argument(
        "--commit-loss",
        dest="study",
        action="store_const",
        const=COMMIT_LOSS,
        help="Interrupt PostgreSQL before or after local checkpoint commit",
    )
    studies.add_argument(
        "--intervention",
        dest="study",
        action="store_const",
        const=INTERVENTION,
        help="Exercise refused corrections and operator decisions after an outage",
    )
    studies.add_argument(
        "--cancellation",
        dest="study",
        action="store_const",
        const=CANCELLATION,
        help="Cancel while authorizing payment and interrupt compensation",
    )
    studies.add_argument(
        "--contenders",
        dest="study",
        action="store_const",
        const=CONTENDERS,
        help="Race four workers and interrupt reconciliation",
    )
    args = parser.parse_args()
    study = args.study
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe, study)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        folder = order_recovery.collect(
            probe / study.source,
            args.sdk,
            args.work.resolve(),
            study.sdk,
            study.patches(probe),
            server_args=study.database_args(probe),
            count=len(study.cases),
        )
        report = summarize(probe, folder, study)
        dump(folder / "summary.json", report)
    else:
        parser.error("Supply both --sdk and an external --work directory")
    print(f"Verified {sum(map(len, report['trials'].values()))} shipping races")


if __name__ == "__main__":
    main()
