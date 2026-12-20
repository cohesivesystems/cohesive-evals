"""Measure concurrent, independent PostgreSQL shipping orders with mixed payment outcomes."""

import argparse
from pathlib import Path
from statistics import median

from cohesive_evals import order_isolation
from cohesive_evals import order_recovery as recovery
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_recovery_storage import RESTORED
from cohesive_evals.paired import TRIALS

WIDTHS = (1, 4, 8)
COUNT = 24
CASES = ("clean", "lost", "retry")


def check_batch(batch, trial, history, orders):
    """Check lane identity, overlap and per-order evidence against the independent schedule."""
    width, step = batch["width"], batch["round"]
    if type(width) is not int or type(step) is not int:
        raise ValueError("Invalid shipping schedule")
    start, duration = batch["start"], batch["elapsed"]
    if any(type(v) is not int or v <= 0 for v in (start, duration)):
        raise ValueError("Invalid batch duration")
    rows = []
    starts = []
    finishes = []
    if len(batch["lanes"]) != width:
        raise ValueError("Wrong number of lanes")
    for lane, sequence in enumerate(batch["lanes"]):
        if len(sequence) != (3 if step < 0 else COUNT // width):
            raise ValueError("Incomplete shipping lane")
        prior = start
        for index, row in enumerate(sequence):
            scenario = CASES[(trial + step + 1 + lane + index) % len(CASES)]
            order = f"{scenario}-{width}-{step}-{lane}-{index}"
            metrics = recovery.checked_order(
                row, order, scenario, history, step < 0, allocations=False
            )
            if type(row["begin"]) is not int or row["begin"] < prior:
                raise ValueError("Overlapping or misordered lane")
            prior = row["begin"] + row["elapsed"]
            if prior > start + duration:
                raise ValueError("Order outside measured batch")
            orders.add(order)
            # A long call can be shared waiting time across lanes. Count affected
            # orders without summing overlapping delays or attributing a cause.
            metrics["maxStoreCallNs"] = max(call["elapsed"] for call in row["calls"])
            rows.append((scenario, metrics))
        starts.append(sequence[0]["begin"])
        finishes.append(sequence[0]["begin"] + sequence[0]["elapsed"])
    if max(starts) >= min(finishes):
        raise ValueError("First orders did not run concurrently")
    return rows


def checked_batches(data, index):
    """Validate a full rotation, including the restart, without using warmups as samples."""
    if (
        data["trial"] != index
        or data["count"] != COUNT
        or data["delayMs"] != 10
        or data["frequency"] != 1_000_000_000
        or data["strategies"] != ["postgres"]
    ):
        raise ValueError("Unexpected concurrent shipping settings")
    history = data["history"]
    recovery.checked_order(
        data["restart"], "restart", "restart", history, True, allocations=False
    )
    orders = {"restart"}
    batches = iter(data["batches"])
    end = 0
    measured = {}
    for step in range(-1, recovery.ROUNDS):
        for offset in range(len(WIDTHS)):
            width = WIDTHS[(index + step + offset) % len(WIDTHS)]
            batch = next(batches, None)
            if not batch or (batch["round"], batch["width"]) != (step, width):
                raise ValueError("Missing or switched shipping batch")
            rows = check_batch(batch, index, history, orders)
            if batch["start"] < end:
                raise ValueError("Overlapping shipping batches")
            end = batch["start"] + batch["elapsed"]
            if step >= 0:
                measured[step, width] = (batch["elapsed"], rows)
    if (
        next(batches, None) is not None
        or history.keys() != orders
        or data["effects"] != 3 * len(orders)
    ):
        raise ValueError("Unexpected shipping effects or batches")
    return measured


def describe(groups, baseline):
    """Report wall-clock throughput and observed latency, pairing equal-size batches."""
    elapsed = [duration for duration, _ in groups]
    samples = [row for _, rows in groups for _, row in rows]
    latency = [row["elapsedMs"] for row in samples]
    ratios = [
        original / current for original, current in zip(baseline, elapsed, strict=True)
    ]
    return {
        "orders": len(samples),
        "ordersPerSecond": len(samples) * 1e9 / sum(elapsed),
        "batchRates": [COUNT * 1e9 / ns for ns in elapsed],
        "pairedSpeedup": median(ratios),
        "fasterBatches": sum(r > 1 for r in ratios),
        "meanConcurrency": sum(latency) * 1e6 / sum(elapsed),
        "medianMs": median(latency),
        "p99Ms": matrix.percentile(latency),
        "maxMs": max(latency),
        "medianStoreMs": median(row["storeMs"] for row in samples),
        "medianHttpMs": median(row["httpMs"] for row in samples),
        "ordersWithLongCalls": sum(
            row["maxStoreCallNs"] >= recovery.STALL_NS for row in samples
        ),
        "maxStoreCallMs": max(row["maxStoreCallNs"] for row in samples) / 1e6,
        "medianByCallMs": {
            kind: median(row[kind + "Ms"] for row in samples)
            for kind in recovery.STORE_CALLS
        },
        "byScenarioMs": {
            case: median(
                row["elapsedMs"]
                for _, rows in groups
                for key, row in rows
                if key == case
            )
            for case in CASES
        },
    }


def summarize(probe, folder):
    """Recompute all accepted trials from the pinned shared worker and independent effects."""
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sdk"] != RESTORED
        or "serverArgs" in manifest
        or "environment" in manifest
    ):
        raise ValueError("Unexpected shipping worker or environment")
    patches = (probe / "parallel" / "parallel.patch",)
    trials = matrix.iter_verified_trials(folder, probe / "matrix", patches, TRIALS)
    groups = {width: [] for width in WIDTHS}
    for index, (_, data) in enumerate(trials):
        order_isolation.verified(data["resources"], quiet=True)
        for (_, width), batch in checked_batches(data, index).items():
            groups[width].append(batch)
    baseline = [ns for ns, _ in groups[1]]
    return {
        "sdk": RESTORED,
        "restarts": len(TRIALS),
        "widths": {str(k): describe(v, baseline) for k, v in groups.items()},
    }


def replay(probe):
    """Reject archived results that no longer agree with the raw trial series."""
    folder = probe / "parallel"
    report = summarize(probe, folder)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale concurrent shipping report")
    return report


def main():
    """Replay the archive or collect the complete sweep in a fresh external directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        patches = (probe / "parallel" / "parallel.patch",)
        folder = recovery.collect(
            probe, args.sdk, args.work.resolve(), RESTORED, patches, count=COUNT
        )
        report = summarize(probe, folder)
        dump(folder / "summary.json", report)
    else:
        parser.error("Supply both --sdk and an external --work, or neither")
    for width, entry in report["widths"].items():
        print(width, "lanes", round(entry["ordersPerSecond"], 2), "orders/s")


if __name__ == "__main__":
    main()
