"""Collect or replay native placement batches from stock read through committed order read."""

import argparse
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.load import percentile
from cohesive_evals.paired import TRIALS, compare

SCENARIOS = (("single", 1, 1), ("parallel", 8, 8), ("contended", 8, 1))
CHECKS = (
    "missing",
    "invalid",
    "insufficient",
    "stale",
    "replay",
    "conflict",
    "rollback",
    "last-unit",
    "duplicate",
)


def batches(data, trial):
    """Verify the entire balanced schedule and yield one set of measurements per arm."""
    if (
        data["trial"] != trial
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["strategies"] != {"sdk": "BindAtomic", "csharp": "Npgsql"}
        or tuple(data["checks"]) != CHECKS
        or len(data["samples"]) != matrix.ROUNDS * len(SCENARIOS) * len(matrix.READERS)
    ):
        raise ValueError("Unexpected placement setup or incomplete checks")
    rows = iter(data["samples"])
    for number in range(matrix.ROUNDS):
        arms = ("sdk", "csharp") if (number + trial) % 2 == 0 else ("csharp", "sdk")
        for step in range(len(SCENARIOS)):
            name, clients, skus = SCENARIOS[(step + trial + number) % len(SCENARIOS)]
            for arm in arms:
                row = next(rows)
                if (
                    row["name"] != name
                    or row["arm"] != arm
                    or row["round"] != number
                    or row["clients"] != clients
                    or row["skus"] != skus
                ):
                    raise ValueError("Changed placement order or contention")
                ticks = row["ticks"]
                retries = row["retries"]
                elapsed = row["elapsed"]
                allocated = row["allocated"]
                if (
                    len(ticks) != matrix.COUNT
                    or len(retries) != matrix.COUNT
                    or any(type(t) is not int or t <= 0 for t in ticks)
                    or type(elapsed) is not int
                    or max(ticks) > elapsed
                    or sum(ticks) > clients * elapsed
                    or type(allocated) is not int
                    or allocated <= 0
                    or any(
                        type(r) is not int or not 0 <= r < matrix.COUNT for r in retries
                    )
                    or (clients == skus and any(retries))
                ):
                    raise ValueError(
                        "Invalid placement timing, allocation or retry count"
                    )
                # Retain the retry count of the latency-ranked request, not the p99 retry count.
                tail = percentile(ticks)
                yield (
                    name,
                    arm,
                    {
                        "p50Us": median(ticks) / 1000,
                        "p99Us": tail / 1000,
                        "p99Retries": retries[ticks.index(tail)],
                        "bytes": allocated / matrix.COUNT,
                        "ordersPerSecond": matrix.COUNT * data["frequency"] / elapsed,
                        "retries": sum(retries),
                    },
                )


def summarize(folder, source):
    """Recompute paired costs and throughput from independent, hash-verified trials."""
    trials = matrix.verified_trials(folder, source, (), TRIALS)
    manifest = read_json(folder / "inputs.json")
    if len(set(manifest["trials"].values())) != len(TRIALS):
        raise ValueError("Repeated placement trial")
    groups = {name: {arm: [] for arm in matrix.READERS} for name, _, _ in SCENARIOS}
    for index, trial in enumerate(TRIALS):
        for name, arm, metrics in batches(trials[trial], index):
            groups[name][arm].append(metrics)
    report = matrix.matrix_summary(groups, trials[TRIALS[0]])
    report["sdk"] = manifest["sdk"]
    report["placements"] = (
        len(TRIALS) * len(trials[TRIALS[0]]["samples"]) * matrix.COUNT
    )
    for name, arms in groups.items():
        rates = {
            key: [row["ordersPerSecond"] for row in rows] for key, rows in arms.items()
        }
        case = report["cases"][name]
        case["ordersPerSecond"] = {
            **{key: median(values) for key, values in rates.items()},
            "pairedRatio": compare(rates["sdk"], rates["csharp"])["pairedRatio"],
        }
        case["medianRetriesAtP99"] = {
            key: median(row["p99Retries"] for row in rows) for key, rows in arms.items()
        }
        case["retries"] = {
            key: sum(row["retries"] for row in rows) for key, rows in arms.items()
        }
    return report


def replay(folder, source):
    """Reject stale summaries even when their compressed observations are intact."""
    report = summarize(folder, source)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale placement summary")
    return report


def main():
    """Replay the checked-in study or collect in a fresh directory with a pinned SDK."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path, help="Order placement probe directory")
    parser.add_argument(
        "--sdk", type=Path, help="SDK Git checkout for fresh collection"
    )
    parser.add_argument("--revision", help="SDK commit to export")
    parser.add_argument("--work", type=Path, help="New disposable collection directory")
    args = parser.parse_args()
    probe = args.probe.resolve()
    source = probe / "matrix"
    if args.work is None and args.sdk is None and args.revision is None:
        result = replay(probe / "native", source)
    else:
        if not args.work or not args.sdk or not args.revision:
            parser.error("Fresh runs require --work, --sdk and --revision together")
        work = args.work.resolve()
        if work.is_relative_to(probe):
            parser.error("Use a disposable directory outside the probe")
        work.mkdir()
        folder = matrix.collect_trials(
            source, args.sdk.resolve(), work, args.revision, (), TRIALS
        )
        result = summarize(folder, source)
        dump(folder / "summary.json", result)
    print(f"Verified {result['placements']:,} placements on {result['sdk']}")


if __name__ == "__main__":
    main()
