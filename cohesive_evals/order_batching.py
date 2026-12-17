"""Collect or verify interleaved PostgreSQL creation batches against EF Core and Npgsql."""

import argparse
from pathlib import Path
from statistics import median

from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS, compare

REVISION = "7bed98c3ba68e29b9bc06819ad0f1566d9fb5775"
SCHEDULES = {"ordinary": False, "expanded": True}
STRATEGIES = {
    "sdk": "Batched",
    "serial": "BindAtomic",
    "ef": "EF Core",
    "csharp": "Npgsql",
}
COMMANDS = {"sdk": 4, "serial": 6, "ef": 3, "csharp": 6}
METRICS = ("cpuUs", *gate.METRICS)


def patches(probe):
    """Extend the pinned admission and handoff driver without changing earlier trials."""
    return (*gate.patches(probe, gate.RUNS[0]), probe / "batching/driver.patch")


def checked(data, index, expanded):
    """Yield matched measurements after checking the schedule, handoffs and command probe."""
    if (
        data["trial"] != index
        or data["strategies"] != STRATEGIES
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["fullTrace"] is not expanded
        or tuple(data["checks"]) != placement.CHECKS
        or len(data["samples"])
        != matrix.ROUNDS * len(placement.SCENARIOS) * len(STRATEGIES)
    ):
        raise ValueError("Unexpected placement setup or incomplete trials")
    if {arm: len(sql) for arm, sql in data["commands"].items()} != COMMANDS:
        raise ValueError("Unexpected PostgreSQL dispatch count")

    # The four cyclic permutations of 0,1,3,2 balance position and predecessor.
    labels = ("sdk", "serial", "ef", "csharp")
    rows = iter(data["samples"])
    for number in range(matrix.ROUNDS):
        for step in range(len(placement.SCENARIOS)):
            scenario = (step + index + number) % len(placement.SCENARIOS)
            name, clients, skus = placement.SCENARIOS[scenario]
            batch = {}
            for offset in (0, 1, 3, 2):
                arm = labels[(number + index + offset) % len(labels)]
                row = next(rows)
                if (
                    row["round"] != number
                    or row["arm"] != arm
                    or row["name"] != name
                    or row["clients"] != clients
                    or row["skus"] != skus
                    or row["handoff"] is not True
                    or type(row["cpuNs"]) is not int
                    or row["cpuNs"] <= 0
                ):
                    raise ValueError("Invalid placement order, contention or CPU clock")
                costs = placement.batch_metrics(row, clients, skus, data["frequency"])
                costs["hints"], _ = gate.handoffs(row, 1)
                costs["cpuUs"] = row["cpuNs"] / (1000 * matrix.COUNT)
                batch[arm] = costs
            yield name, batch


def effect(rows, control):
    """Compare the batched SDK with one control within rounds and within each trial."""
    result = {}
    for metric in METRICS:
        candidate = [row["sdk"][metric] for row in rows]
        baseline = [row[control][metric] for row in rows]
        paired = compare(candidate, baseline)
        wins = paired["faster"]
        if metric == "ordersPerSecond":
            wins = compare(baseline, candidate)["faster"]
        result[metric] = {
            "ratio": paired["pairedRatio"],
            "wins": wins,
            "pairs": paired["pairs"],
            "trialRatios": [
                compare(
                    candidate[start : start + matrix.ROUNDS],
                    baseline[start : start + matrix.ROUNDS],
                )["pairedRatio"]
                for start in range(0, len(rows), matrix.ROUNDS)
            ],
        }
    return result


def summarize(probe, folder, expanded):
    """Verify the SDK, driver, assemblies and raw files before pairing any workloads."""
    trials = matrix.verified_trials(folder, probe / "matrix", patches(probe), TRIALS)
    inputs = read_json(folder / "inputs.json")
    if inputs["sdk"] != REVISION or "environment" in inputs:
        raise ValueError("Unexpected SDK or runtime override")
    rows = {case: [] for case, _, _ in placement.SCENARIOS}
    for index, trial in enumerate(TRIALS):
        for case, batch in checked(trials[trial], index, expanded):
            rows[case].append(batch)
    return {
        "orders": sum(map(len, rows.values())) * len(STRATEGIES) * matrix.COUNT,
        "commands": COMMANDS,
        "cases": {
            case: {
                "medians": {
                    arm: {
                        metric: median(row[arm][metric] for row in batches)
                        for metric in METRICS
                    }
                    for arm in STRATEGIES
                },
                "handoffs": {
                    arm: sum(row[arm]["hints"] for row in batches) for arm in STRATEGIES
                },
                "sdkOver": {
                    arm: effect(batches, arm) for arm in STRATEGIES if arm != "sdk"
                },
            }
            for case, batches in rows.items()
        },
    }


def replay(probe):
    """Reject different builds across trace schedules or any stale archived summary."""
    reports = {}
    binaries = None
    for name, expanded in SCHEDULES.items():
        folder = probe / "batching" / name
        assemblies = read_json(folder / "inputs.json")["binaries"]
        if binaries is not None and assemblies != binaries:
            raise ValueError("Different builds between schedules")
        binaries = assemblies
        reports[name] = summarize(probe, folder, expanded)
        if reports[name] != read_json(folder / "summary.json"):
            raise ValueError("Stale batch comparison")
    return reports


def collect(probe, sdk, work):
    """Build once outside the checkout and preserve both schedules without replacing archives."""
    work.mkdir()
    gate.export_sdk(sdk, REVISION, work / "sdk")
    source = probe / "matrix"
    overlays = patches(probe)
    client = gate.build(source, work, patch=overlays)
    for name, expanded in SCHEDULES.items():
        root = work / name
        root.mkdir()
        folder = matrix.capture_trials(
            source, client, root, REVISION, overlays, TRIALS, str(expanded)
        )
        dump(folder / "summary.json", summarize(probe, folder, expanded))


def main():
    """Replay by default or require a checkout and fresh output path for collection."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(report['orders'] for report in reports.values()):,} placements"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error("Use --sdk and a new --work directory outside the probe together")


if __name__ == "__main__":
    main()
