"""Measure queue time and paired revision handoff for native order placement."""

import argparse
from pathlib import Path
from statistics import median
from typing import NamedTuple

from cohesive_evals import order_placement as placement
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build
from cohesive_evals.paired import TRIALS, compare

REVISION = "f0b8c63637c8ec4942823917778c526026dd2147"
PHASES = ("wait", "read", "commit", "readback")
METRICS = ("p50Us", "p99Us", "ordersPerSecond", "bytes")


class Run(NamedTuple):
    """One complete schedule, including independent gates, trace reads and launch order."""

    name: str
    groups: int = 1
    trace: bool = False
    reverse: bool = False


RUNS = (
    Run("handoff"),
    Run("handoff-split", groups=2, reverse=True),
    Run("read-handoff", trace=True),
    Run("handoff-repeat", reverse=True),
)


def patches(probe, run):
    """Apply diagnostics after the original gate driver, preserving the old archive."""
    gate = (probe / "admission.patch",)
    if run is None:
        return (*gate, probe / "queue.patch")
    trace = placement.evidence_patches(probe) if run.trace else ()
    return (*gate, probe / "handoff.patch", *trace)


def phases(row):
    """Measure phase medians and summed client time on single-attempt placements."""
    if any(row["retries"]) or any(len(row[k]) != matrix.COUNT for k in PHASES):
        raise ValueError("Incomplete single-attempt profile")
    for i, ticks in enumerate(row["ticks"]):
        # An uncontended semaphore can enter within one clock tick.
        parts = {key: row[key][i] for key in PHASES}
        if (
            any(
                type(value) is not int or value < 0 or (key != "wait" and value == 0)
                for key, value in parts.items()
            )
            or sum(parts.values()) > ticks
        ):
            raise ValueError("Invalid queue timing")
    return {k: (median(row[k]) / 1000, sum(row[k]) / sum(row["ticks"])) for k in PHASES}


def queue_summary(trials):
    """Separate gate wait, version read, atomic transaction and final order read."""
    rows = {
        name: {arm: [] for arm in matrix.READERS} for name, _, _ in placement.SCENARIOS
    }
    for index, trial in enumerate(TRIALS):
        data = trials[trial]
        if data["groups"] != 1:
            raise ValueError("Expected one local gate")
        for row, (name, arm, costs) in zip(
            data["samples"], placement.batches(data, index), strict=True
        ):
            rows[name][arm].append((costs["p50Us"], phases(row)))
    return {
        name: {
            arm: {
                "p50Us": median(t for t, _ in samples),
                **{
                    phase: {
                        "medianUs": median(values[phase][0] for _, values in samples),
                        "share": median(values[phase][1] for _, values in samples),
                    }
                    for phase in PHASES
                },
            }
            for arm, samples in arms.items()
        }
        for name, arms in rows.items()
    }


def handoffs(row, groups, *, orders=matrix.COUNT):
    """Require an initial read or hint per order and a fresh read on every retry."""
    if len(row["handed"]) != orders or len(row["stockReads"]) != orders:
        raise ValueError("Incomplete revision sources")
    count = 0
    stale = 0
    for hint, reads, retries in zip(
        row["handed"], row["stockReads"], row["retries"], strict=True
    ):
        if (
            type(hint) is not bool
            or type(reads) is not int
            or reads + int(hint) != 1 + retries
            or (hint and (not row["handoff"] or row["skus"] == row["clients"]))
            or (groups == 1 and retries)
        ):
            raise ValueError("Invalid revision source or retry")
        count += hint
        stale += hint and retries > 0
    if count > orders - min(row["clients"], groups):
        raise ValueError("Missing initial version read")
    return count, stale


def policies(data, index, run):
    """Check the interleaved driver order before validating both complete native schedules."""
    if data["groups"] != run.groups or data["reversed"] is not run.reverse:
        raise ValueError("Unexpected gate schedule")
    rows = data["samples"]
    width = len(matrix.READERS)
    separate = {False: [], True: []}
    for offset in range(0, len(rows), width * 2):
        number = offset // (width * 2 * len(placement.SCENARIOS))
        first = (((number + index) & 2) == 0) != run.reverse
        for start, enabled in ((offset, first), (offset + width, not first)):
            for row in rows[start : start + width]:
                if row["handoff"] is not enabled:
                    raise ValueError("Changed handoff order")
                separate[enabled].append(row)
    for enabled, samples in separate.items():
        checked = placement.batches({**data, "samples": samples}, index)
        for row, (name, arm, costs) in zip(samples, checked, strict=True):
            costs["hints"], costs["staleHints"] = handoffs(row, run.groups)
            yield enabled, name, arm, costs


def effect(before, after):
    """Compare aligned batches within rounds. Throughput wins when the ratio exceeds one."""
    report = {}
    for key in METRICS:
        a, b = ([r[key] for r in rows] for rows in (before, after))
        result = compare(b, a)
        report[key] = {
            "before": median(a),
            "after": median(b),
            "ratio": result["pairedRatio"],
            "wins": sum(y > x for x, y in zip(a, b, strict=True))
            if key == "ordersPerSecond"
            else result["faster"],
        }
    for key in ("hints", "staleHints", "retries"):
        report[key] = {
            label: sum(row[key] for row in rows)
            for label, rows in (("before", before), ("after", after))
        }
    return report


def paired_summary(trials, run):
    """Compare both scheduling policies and both implementations on matched rounds."""
    rows = {
        name: {arm: {False: [], True: []} for arm in matrix.READERS}
        for name, _, _ in placement.SCENARIOS
    }
    for index, trial in enumerate(TRIALS):
        for enabled, name, arm, costs in policies(trials[trial], index, run):
            rows[name][arm][enabled].append(costs)
    return {
        name: {
            **{
                arm: effect(samples[False], samples[True])
                for arm, samples in arms.items()
            },
            "sdkOverCsharp": {
                key: compare(
                    [r[key] for r in arms["sdk"][True]],
                    [r[key] for r in arms["csharp"][True]],
                )["pairedRatio"]
                for key in METRICS
            },
        }
        for name, arms in rows.items()
    }


def summarize(probe, folder, run, *, revision=REVISION):
    """Check source and trial hashes, runtime and SDK, then recompute the full report."""
    trials = matrix.verified_trials(
        folder, probe / "matrix", patches(probe, run), TRIALS
    )
    manifest = read_json(folder / "inputs.json")
    version = placement.ADMISSION_REVISION if run is None else revision
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    first = trials[TRIALS[0]]
    if (
        manifest["sdk"] != version
        or first["postgresImage"] != runtime["postgres"]
        or first["runtimes"] != runtime["dotnet"]
    ):
        raise ValueError("Changed admission SDK or runtime")
    cases = queue_summary(trials) if run is None else paired_summary(trials, run)
    return {
        "sdk": version,
        "orders": sum(len(t["samples"]) * matrix.COUNT for t in trials.values()),
        "cases": cases,
    }


def verify_conflict(probe, folder, *, revision=REVISION):
    """Require an intervening C# write, stale SDK rejection and verified fresh retry."""
    trials = matrix.verified_trials(
        folder, probe / "matrix", (probe / "force-conflict.patch",), TRIALS[:1]
    )
    data = trials[TRIALS[0]]
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    if (
        read_json(folder / "inputs.json")["sdk"] != revision
        or data["postgresImage"] != runtime["postgres"]
        or data["runtimes"] != runtime["dotnet"]
        or data["strategies"] != {"sdk": "BindAtomic", "csharp": "Npgsql"}
        or (
            data["hint"],
            data["observed"],
            data["stale"],
            data["retry"],
            data["verified"],
        )
        != (1, 2, "Stale", "Placed", 3)
    ):
        raise ValueError("Failed external revision check")


def replay(probe):
    """Reject repeated trials, mixed builds or edited summaries."""
    verify_conflict(probe, probe / "force-conflict")
    reports = {}
    binaries = {}
    hashes = set()
    for run in (None, *RUNS):
        name = "queue" if run is None else run.name
        folder = probe / name
        manifest = read_json(folder / "inputs.json")
        for digest in manifest["trials"].values():
            if digest in hashes:
                raise ValueError("Reused handoff trial")
            hashes.add(digest)
        if run is not None and manifest["binaries"] != binaries.setdefault(
            run.trace, manifest["binaries"]
        ):
            raise ValueError("Changed handoff binary")
        reports[name] = summarize(probe, folder, run)
        if reports[name] != read_json(folder / "summary.json"):
            raise ValueError("Stale handoff report")
    return reports


def collect(probe, sdk, work):
    """Rebuild the pinned profile and both timing drivers in a fresh workspace."""
    work.mkdir()
    source = probe / "matrix"
    profile = work / "queue"
    profile.mkdir()
    folder = matrix.collect_trials(
        source,
        sdk,
        profile,
        placement.ADMISSION_REVISION,
        patches(probe, None),
        TRIALS,
        "1",
    )
    dump(folder / "summary.json", summarize(probe, folder, None))
    collect_timing(probe, sdk, work, REVISION)


def collect_timing(probe, sdk, work, revision):
    """Test conflicts and run both handoff policies on the given SDK revision."""
    source = probe / "matrix"
    check = work / "force-conflict"
    check.mkdir()
    verified = matrix.collect_trials(
        source,
        sdk,
        check,
        revision,
        (probe / "force-conflict.patch",),
        TRIALS[:1],
        "force-conflict",
    )
    verify_conflict(probe, verified, revision=revision)
    clients = {}
    for run in RUNS:
        if run.trace not in clients:
            root = work / ("trace" if run.trace else "ordinary")
            root.mkdir()
            export_sdk(sdk, revision, root / "sdk")
            clients[run.trace] = build(source, root, patch=patches(probe, run))
        root = work / run.name
        root.mkdir()
        folder = matrix.capture_trials(
            source,
            clients[run.trace],
            root,
            revision,
            patches(probe, run),
            TRIALS,
            str(run.groups),
            str(run.reverse),
        )
        dump(folder / "summary.json", summarize(probe, folder, run, revision=revision))


def main():
    """Replay by default, or collect clean builds with both required paths supplied."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(row['orders'] for row in reports.values()):,} gate study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error("Use --sdk and a new --work directory outside the probe together")


if __name__ == "__main__":
    main()
