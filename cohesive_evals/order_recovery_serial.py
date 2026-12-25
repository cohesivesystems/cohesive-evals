"""Isolate the single-lane reader change with adjacent, counterbalanced shipping orders."""

import argparse
import shutil
from pathlib import Path
from statistics import correlation, mean, median

from cohesive_evals import order_isolation
from cohesive_evals import order_recovery as recovery
from cohesive_evals import order_recovery_parallel as parallel
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS, compare

ROUNDS = 6
ARMS = ("baseline", "candidate")
ADAPTER = "Cohesive.Adapters.Postgres.dll"


def overlays(probe):
    """Use the shared PostgreSQL fixture with only the scheduling driver replaced."""
    source = probe / "parallel"
    return source / "parallel.patch", source / "cache/serial/serial.patch"


def prepare(probe, sdk, work):
    """Build both pinned SDKs in isolation and package them under the same controller."""
    patches = overlays(probe)
    parent, client = (
        recovery.prepare_worker(probe, sdk, work / arm, revision, patches)
        for arm, revision in zip(ARMS, (parallel.SDK, parallel.BOUNDED), strict=True)
    )
    shutil.copytree(parent.parent, client.parent / "baseline")
    return client, {"sdk": parallel.SDK, "binaries": matrix.binaries(parent)}


def check_builds(data, manifest):
    """Match the executable and loaded adapter reported by each child to its export."""
    parent = manifest["baseline"]
    if (
        manifest["sdk"] != parallel.BOUNDED
        or parent["sdk"] != parallel.SDK
        or manifest["binaries"][ADAPTER] == parent["binaries"][ADAPTER]
        or "environment" in manifest
        or "serverArgs" in manifest
    ):
        raise ValueError("Unexpected serial SDK comparison")
    for arm, build in zip(ARMS, (parent, manifest), strict=True):
        files = build["binaries"]
        if data[arm + "Build"] != {
            "client": files["matrix.dll"],
            "adapter": files[ADAPTER],
        }:
            raise ValueError(f"Wrong worker build for {arm}")


def checked_pairs(data, index, manifest):
    """Verify counterbalancing, serial admission and durable evidence before timing."""
    check_builds(data, manifest)
    if (
        data["trial"] != index
        or data["count"] != ROUNDS
        or data["delayMs"] != 10
        or data["frequency"] != 1_000_000_000
    ):
        raise ValueError("Unexpected serial shipping settings")
    history = data["history"]
    restart = data["restart"]
    recovery.checked_order(
        restart, "restart", "restart", history, True, allocations=False
    )
    orders = {"restart"}
    end = restart["begin"] + restart["elapsed"]
    # Linux Stopwatch timestamps use a common monotonic clock across both workers.
    pending = iter(data["pairs"])
    batches = []
    for step in range(-1, ROUNDS):
        batch = []
        for i in range(6 if step < 0 else parallel.COUNT):
            pair = next(pending, None)
            if pair is None:
                raise ValueError("Missing serial pair")
            scenario = parallel.CASES[(index + step + 1 + i) % 3]
            schedule = ARMS if (index + step + i) % 2 == 0 else ARMS[::-1]
            results = {"case": scenario, "first": schedule[0]}
            for slot, arm in zip(("first", "second"), schedule, strict=True):
                sample = pair[slot]
                row = sample["row"]
                if type(row["begin"]) is not int or row["begin"] < end:
                    raise ValueError("Overlapping serial work")
                end = row["begin"] + row["elapsed"]
                tag = "a" if arm == "baseline" else "b"
                order = f"{scenario}-{tag}-{step}-{i}"
                metrics = recovery.checked_order(
                    row, order, scenario, history, step < 0, allocations=False
                )
                orders.add(order)
                for key in ("cpu", "pause"):
                    ticks = sample[key + "Ticks"]
                    if type(ticks) is not int or ticks < 0:
                        raise ValueError("Invalid worker counter")
                    metrics[key + "Ms"] = ticks / 10_000
                results[arm] = metrics
            batch.append(results)
        if step >= 0:
            batches.append(batch)
    if (
        next(pending, None) is not None
        or history.keys() != orders
        or data["effects"] != 3 * len(orders)
    ):
        raise ValueError("Unexpected serial pairs or effects")
    return batches


def summarize(batches):
    """Pair adjacent orders and compare equal-work rates excluding controller time."""
    pairs = [pair for batch in batches for pair in batch]

    def values(arm, key, group=pairs):
        """Extract one worker metric in the original paired order."""
        return [pair[arm][key] for pair in group]

    def timings(arm):
        """Keep CPU and GC totals separate from non-overlapping wall-clock phases."""
        elapsed = values(arm, "elapsedMs")
        return {
            "medianMs": median(elapsed),
            "p99Ms": matrix.percentile(elapsed),
            "maxMs": max(elapsed),
            "workerCpuMs": sum(values(arm, "cpuMs")),
            "pauseMs": sum(values(arm, "pauseMs")),
            "medianLoadMs": median(values(arm, "loadMs")),
        }

    def paired(group, key="elapsedMs"):
        """Compare each candidate with its matching scenario and position."""
        return compare(values("candidate", key, group), values("baseline", key, group))

    def batch_medians(key):
        """Match the original sweep statistic at the same 24 orders per arm."""
        before, after = (
            [median(values(arm, key, batch)) for batch in batches] for arm in ARMS
        )
        return compare(after, before)

    before, after = (
        [sum(values(arm, "elapsedMs", batch)) for batch in batches] for arm in ARMS
    )
    return {
        "serviceRateRatio": median(a / b for a, b in zip(before, after, strict=True)),
        "fasterBatches": sum(a > b for a, b in zip(before, after, strict=True)),
        "batches": len(batches),
        "batchMedians": {key: batch_medians(key) for key in ("elapsedMs", "loadMs")},
        "timings": {arm: timings(arm) for arm in ARMS},
        "paired": {
            key: paired(pairs, key)
            for key in ("elapsedMs", "loadMs", "commitMs", "storeMs", "httpMs")
        },
        "byCase": {
            case: paired([pair for pair in pairs if pair["case"] == case])
            for case in parallel.CASES
        },
        "byLeader": {
            arm: paired([pair for pair in pairs if pair["first"] == arm])
            for arm in ARMS
        },
    }


def host_samples(data, batch):
    """Bracket the original Linux batch on the Mac without equating clock epochs."""
    resources = data["resources"]
    host = resources["physicalHost"]
    before = resources["before"]["timeNs"]
    after = resources["after"]["timeNs"]
    last = data["batches"][-1]
    # A four-second lease wait precedes restart. The final batch finishes before
    # the after snapshot. Only use the intersection across possible clock offsets.
    latest_start = after - (last["start"] + last["elapsed"] - batch["start"])
    earliest_end = (
        before
        + 4_000_000_000
        + (batch["start"] + batch["elapsed"] - data["restart"]["begin"])
    )
    margin = 250_000_000
    return [
        point["otherTenths"] / (10 * host["cores"])
        for point in host["during"]
        if latest_start + margin < point["timeNs"] < earliest_end - margin
    ]


def original_windows(probe):
    """Relate the earlier one-lane rate differences to sampled competing CPU usage."""
    root = probe / "parallel/cache"
    rows = {}
    for series in ("", "repeat"):
        for arm, (revision, patches) in parallel.cache_builds(probe).items():
            trials = parallel.verified(
                probe, root / series / arm, revision, patches, TRIALS
            )
            for name, data, _ in trials:
                for batch in data["batches"]:
                    if batch["round"] < 0 or batch["width"] != 1:
                        continue
                    key = f"{series or 'initial'}/{name}/{batch['round']}"
                    rows.setdefault(key, {})[arm] = {
                        "cpuPercent": host_samples(data, batch),
                        "ordersPerSecond": parallel.COUNT * 1e9 / batch["elapsed"],
                    }
    delta, ratios = [], []
    for pair in rows.values():
        old, new = pair["baseline"], pair["candidate"]
        delta.append(mean(new["cpuPercent"]) - mean(old["cpuPercent"]))
        ratios.append(new["ordersPerSecond"] / old["ordersPerSecond"])
    return {"pairs": rows, "cpuDeltaVsRateRatio": round(correlation(delta, ratios), 6)}


def report_for(probe, folder):
    """Check the native trial series and retain excluded host failures separately."""
    manifest = read_json(folder / "inputs.json")
    trials = matrix.iter_verified_trials(
        folder, probe / "matrix", overlays(probe), TRIALS, strategy_key="baselineBuild"
    )
    rows = {}
    excluded = []
    end = 0
    for index, (name, data) in enumerate(trials):
        resources = order_isolation.verified(data["resources"], quiet=True)
        if resources["before"]["timeNs"] <= end:
            raise ValueError("Overlapping serial trials")
        end = resources["after"]["timeNs"]
        rows[name] = checked_pairs(data, index, manifest)
        if index == 0:
            for token, slot, rejected in recovery.excluded_inputs(folder, data):
                checked_pairs(rejected, slot, manifest)
                excluded.append(token)
    # Keep every launch in the primary estimate and quantify its sensitivity.
    sensitivity = {}
    for omitted in TRIALS:
        batches = [batch for name in rows if name != omitted for batch in rows[name]]
        sensitivity[omitted] = {
            arm: matrix.percentile(
                [pair[arm]["elapsedMs"] for batch in batches for pair in batch]
            )
            for arm in ARMS
        }
    return {
        "originalWindows": original_windows(probe),
        "p99MsWithoutTrial": sensitivity,
        "excluded": excluded,
        "all": summarize([batch for series in rows.values() for batch in series]),
        "trials": {name: summarize(series) for name, series in rows.items()},
    }


def replay(probe):
    """Require the checked-in summary to follow from the archived samples."""
    folder = probe / "parallel/cache/serial"
    report = report_for(probe, folder)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale serial shipping report")
    return report


def collect(probe, sdk, work):
    """Run a fresh database per trial, retaining both build manifests and raw orders."""
    client, parent = prepare(probe, sdk, work)
    result = matrix.capture_trials(
        probe / "matrix",
        client,
        work,
        parallel.BOUNDED,
        overlays(probe),
        TRIALS,
        str(ROUNDS),
        isolation=order_isolation.QuietHost,
    )
    manifest = read_json(result / "inputs.json")
    manifest["baseline"] = parent
    dump(result / "inputs.json", manifest)
    report = report_for(probe, result)
    dump(result / "summary.json", report)
    return report


def main():
    """Replay the serial study or collect from both pinned revisions in fresh scratch space."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        report = collect(probe, args.sdk, args.work.resolve())
    else:
        parser.error("Supply both --sdk and a fresh external --work directory")
    print(report["all"])


if __name__ == "__main__":
    main()
