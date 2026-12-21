"""Verify ordered effects and checkpoint ownership when workers contest one shipment."""

import argparse
from pathlib import Path

from cohesive_evals import order_isolation, order_recovery
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS

SDK = "29d0490b2fc7da58cce97efdf3ce128659075834"
SCENARIOS = {"live": "clean", "paused": "lost", "absent": "retry"}
LEASE_TICKS = 30_000_000  # Three seconds in .NET TimeSpan ticks.


def check_snapshot(state, worker, fence, *, complete):
    """Require a valid lease and the expected payment and terminal state at this boundary."""
    if (
        state["owner"] != worker
        or state["fence"] != fence
        or state["revision"] <= 0
        or state["expires"] - state["renewed"] != LEASE_TICKS
        or state["terminal"] != ("Completed" if complete else "None")
        or state["payment"] != ("Dispositioned" if complete else "Dispatched")
    ):
        raise ValueError("Wrong ownership or checkpoint state")


def check_result(result, steps, *, complete, attempts, reconciliations):
    """Check each recovery boundary and the evidence counts returned by this worker."""
    if result["steps"] != steps:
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


def checked_trial(data, index):
    """Require all three cases exactly once in the prescribed process launch order."""
    cases = list(SCENARIOS)
    if (
        data["trial"] != index
        or data["count"] != len(cases)
        or data["delayMs"] != 10
        or data["strategies"] != sorted(cases)
        or [race["order"] for race in data["races"]] != cases[index:] + cases[:index]
        or data["history"].keys() != SCENARIOS.keys()
        or data["actors"].keys() != SCENARIOS.keys()
        or data["effects"] != 3 * len(cases)
    ):
        raise ValueError("Wrong takeover schedule or effect count")
    rows = {}
    for race in data["races"]:
        name = race["order"]
        rows[name] = check_race(race, data["history"][name], data["actors"][name])
    return rows


def patches(probe):
    """Pin the takeover controller separately from the historical shipping driver."""
    return (probe / "takeover/takeover.patch",)


def summarize(probe, folder):
    """Validate native inputs, guest isolation and every order including CPU exclusions."""
    manifest = read_json(folder / "inputs.json")
    if manifest["sdk"] != SDK or "serverArgs" in manifest or "environment" in manifest:
        raise ValueError("Unexpected takeover build or environment")
    trials = matrix.iter_verified_trials(
        folder, probe / "matrix", patches(probe), TRIALS
    )
    results = {}
    excluded = []
    end = 0
    for index, (name, data) in enumerate(trials):
        resources = order_isolation.verified(data["resources"], quiet=True)
        if resources["before"]["timeNs"] <= end:
            raise ValueError("Overlapping takeover trials")
        end = resources["after"]["timeNs"]
        results[name] = checked_trial(data, index)
        if index == 0:
            for token, slot, rejected in order_recovery.excluded_inputs(folder, data):
                checked_trial(rejected, slot)
                excluded.append(token)
    return {"trials": results, "excluded": excluded}


def replay(probe):
    """Fail when the committed summary differs from the verified provider evidence."""
    folder = probe / "takeover"
    report = summarize(probe, folder)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale shipment takeover report")
    return report


def main():
    """Replay the archive by default, or collect on the dedicated Linux guest."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        folder = order_recovery.collect(
            probe,
            args.sdk,
            args.work.resolve(),
            SDK,
            patches(probe),
            count=len(SCENARIOS),
        )
        report = summarize(probe, folder)
        dump(folder / "summary.json", report)
    else:
        parser.error("Supply both --sdk and an external --work directory")
    print(f"Verified {sum(map(len, report['trials'].values()))} shipping races")


if __name__ == "__main__":
    main()
