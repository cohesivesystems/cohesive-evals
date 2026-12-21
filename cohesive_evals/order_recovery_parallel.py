"""Measure concurrent, independent PostgreSQL shipping orders with mixed payment outcomes."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from cohesive_evals import order_isolation
from cohesive_evals import order_recovery as recovery
from cohesive_evals import order_recovery_storage as storage
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS, compare

SDK = "437068088118b4c3eb0520599f6725747f351ff6"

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


def load_path(call):
    """Check the ordered, nonoverlapping phases of one standalone PostgreSQL read."""
    phases = call["phases"]
    if call["kind"] != "load":
        if phases is not None:
            raise ValueError("Unexpected clock on a non-load call")
        return None
    prefix = ("open", "root", "fetch", "materialize", "verifyPages")
    suffix = ("restore", "providerClock", "reference", "finish")
    if (
        not isinstance(phases, dict)
        or any(type(value) is not int or value < 0 for value in phases.values())
        or sum(phases.values()) > call["elapsed"]
    ):
        raise ValueError("Invalid concurrent load intervals")
    sequence = tuple(phases)
    if sequence == (*prefix, "exact", *suffix):
        return "exact"
    if sequence == (*prefix, "history", "decode", "encoding", "same", *suffix):
        return "history"
    for reason in ("cold", "same", "other"):
        if sequence == (*prefix, "decode", "encoding", reason, *suffix):
            return reason
    raise ValueError("Unexpected concurrent reconstruction path")


def profile(data):
    """Decompose mean load time per order and distinguish full reads from verified reuse."""
    totals = {str(width): Counter() for width in WIDTHS}
    for call in data["restart"]["calls"]:
        load_path(call)
    for batch in data["batches"]:
        counts = totals[str(batch["width"])]
        for lane in batch["lanes"]:
            for row in lane:
                if batch["round"] >= 0:
                    counts["orders"] += 1
                for call in row["calls"]:
                    path = load_path(call)
                    if path is None or batch["round"] < 0:
                        continue
                    counts[path + "Count"] += 1
                    counts["calls"] += 1
                    counts["loadNs"] += call["elapsed"]
                    for name, elapsed in call["phases"].items():
                        counts[name + "Ns"] += elapsed
                    counts["unmeasuredNs"] += call["elapsed"] - sum(
                        call["phases"].values()
                    )
    return {
        width: {
            "orders": values["orders"],
            "calls": values["calls"],
            "paths": {
                key: values[key + "Count"]
                for key in ("exact", "history", "cold", "same", "other")
            },
            "msPerOrder": {
                key[:-2]: value / 1e6
                for key, value in storage.per_order(values)["means"].items()
                if key.endswith("Ns")
            },
        }
        for width, values in totals.items()
    }


def overlays(probe, role, *, clocks=False):
    """Select the shared or per-lane adapter over the same PostgreSQL authority."""
    root = probe / "parallel"
    patches = (root / "parallel.patch",)
    if role == "candidate":
        patches += (root / "loads" / "lane.patch",)
    elif role != "baseline":
        raise ValueError("Unknown adapter placement")
    if clocks:
        patches += (root / "loads" / "clock.patch", root / "loads" / "phases.patch")
    return patches


def verified(probe, folder, revision, patches, names):
    """Read the pinned native rotations, rejecting runtime changes and damaged histories."""
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sdk"] != revision
        or "serverArgs" in manifest
        or "environment" in manifest
    ):
        raise ValueError("Unexpected shipping worker or environment")
    trials = matrix.iter_verified_trials(folder, probe / "matrix", patches, names)
    for index, (name, data) in enumerate(trials):
        order_isolation.verified(data["resources"], quiet=True)
        yield name, data, checked_batches(data, index)


def summarize(
    probe, folder, *, revision=storage.RESTORED, role="baseline", windows=None
):
    """Recompute batch rates, retaining per-round times for the adapter comparison."""
    groups = {width: [] for width in WIDTHS}
    trials = verified(probe, folder, revision, overlays(probe, role), TRIALS)
    for name, data, batches in trials:
        if windows is not None:
            if any(
                "phases" in call
                for batch in data["batches"]
                for lane in batch["lanes"]
                for row in lane
                for call in row["calls"]
            ):
                raise ValueError("Unexpected diagnostic clock in timing trial")
            windows[name, role] = data["resources"]
        for (_, width), batch in batches.items():
            groups[width].append(batch)
    baseline = [ns for ns, _ in groups[1]]
    widths = {}
    for width, series in groups.items():
        report = describe(series, baseline)
        if windows is not None:
            report["batchNs"] = [ns for ns, _ in series]
            for metric in ("loadMs", "elapsedMs"):
                report[metric] = [
                    median(row[metric] for _, row in rows) for _, rows in series
                ]
        widths[str(width)] = report
    report = {"sdk": revision, "restarts": len(TRIALS), "widths": widths}
    if windows is not None:
        # A CPU exclusion must still satisfy every recovery assertion. Never
        # append these samples to a timing group.
        excluded = []
        for attempt, index, raw in recovery.excluded_inputs(folder, data):
            checked_batches(raw, index)
            excluded.append(attempt)
        report["excluded"] = excluded
    return report


def load_summary(probe, folder):
    """Compare identical SDK pins with phase diagnostics separate from native timings."""
    profiles = {}
    timings = {}
    windows = {}
    for role in ("baseline", "candidate"):
        patches = overlays(probe, role, clocks=True)
        diagnostic = folder / "profiles" / role
        ((_, data, _),) = verified(probe, diagnostic, SDK, patches, TRIALS[:1])
        profiles[role] = profile(data)
        timings[role] = summarize(
            probe, folder / role, revision=SDK, role=role, windows=windows
        )
    previous = 0
    for _, name, role in storage.alternating_trials():
        window = windows[name, role]
        if not previous < window["before"]["timeNs"] < window["after"]["timeNs"]:
            raise ValueError("Overlapping or misordered shipping trials")
        previous = window["after"]["timeNs"]
    paired = {}
    for width in map(str, WIDTHS):
        base = timings["baseline"]["widths"][width]
        lane = timings["candidate"]["widths"][width]
        paired[width] = {
            key: compare(lane[key], base[key]) for key in ("loadMs", "elapsedMs")
        }
        # Compare elapsed times for equal work so 'faster' always means less time.
        paired[width]["batchDuration"] = compare(lane["batchNs"], base["batchNs"])
    return {"sdk": SDK, "profiles": profiles, "timings": timings, "paired": paired}


def collect_loads(probe, sdk, work):
    """Build both instrumented profiles, then alternate uninstrumented timed workers."""
    builds = {}
    for role in ("baseline", "candidate"):
        patches = overlays(probe, role, clocks=True)
        recovery.collect(
            probe,
            sdk,
            work / "profiles" / role,
            SDK,
            patches[:-1],
            names=TRIALS[:1],
            sdk_patch=patches[-1],
            count=COUNT,
        )
        builds[role] = (SDK, overlays(probe, role))
    folder = storage.collect_pair(probe, sdk, work, builds, COUNT)
    (folder / "profiles").mkdir()
    for role in builds:
        (work / "profiles" / role / "results").rename(folder / "profiles" / role)
    return folder


def replay(probe, *, loads=False):
    """Reject archived results that no longer agree with the raw trial series."""
    folder = probe / "parallel"
    if loads:
        folder = folder / "loads"
    report = load_summary(probe, folder) if loads else summarize(probe, folder)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale concurrent shipping report")
    return report


def main():
    """Replay the archive or collect the complete sweep in a fresh external directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument(
        "--loads",
        action="store_true",
        help="Profile checkpoint loads and compare adapter placement",
    )
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe, loads=args.loads)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        if args.loads:
            folder = collect_loads(probe, args.sdk, args.work.resolve())
            report = load_summary(probe, folder)
        else:
            folder = recovery.collect(
                probe,
                args.sdk,
                args.work.resolve(),
                storage.RESTORED,
                overlays(probe, "baseline"),
                count=COUNT,
            )
            report = summarize(probe, folder)
        dump(folder / "summary.json", report)
    else:
        parser.error("Supply both --sdk and an external --work, or neither")
    if args.loads:
        print("Verified concurrent checkpoint loads on", report["sdk"])
        return
    for width, entry in report["widths"].items():
        print(width, "lanes", round(entry["ordersPerSecond"], 2), "orders/s")


if __name__ == "__main__":
    main()
