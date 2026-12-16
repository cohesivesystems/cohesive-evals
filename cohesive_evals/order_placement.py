"""Collect or replay native placement batches from stock read through committed order read."""

import argparse
import gzip
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import (
    build,
    checked_traffic,
    percentile,
    read_trials,
)
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import capture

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


def save_profile(folder, arm, record):
    """Store only aggregate allocation sites in the shared compressed trial format."""
    raw = json.dumps(record, separators=(",", ":")).encode()
    (folder / f"{arm}.json.gz").write_bytes(gzip.compress(raw, mtime=0))


def collect_profiles(probe, sdk, work, revision):
    """Collect separate, marked eight-client processes for the SDK and C# control."""
    source = probe / "matrix"
    patch = probe / "profile.patch"
    analyzer_source = probe.parent / "order-details-http/cpu/Stacks"
    export_sdk(sdk, revision, work / "sdk")
    client = build(source, work, patch=patch)
    analyzer = build(analyzer_source, work)
    folder = work / "results"
    folder.mkdir()
    for arm in matrix.READERS:
        record = matrix.capture_allocations(work, client, analyzer, arm)
        record.update(
            sdk=revision,
            client=sha(client),
            analyzer=sha(analyzer),
            patch=sha(patch),
            sources=matrix.sources(source),
        )
        save_profile(folder, arm, record)
    return folder


INTERPRETER = "Cohesive.Processes.Execution.ProcessReferenceInterpreter+"
SCHEDULER_SITES = (
    "Engine+<RunAsync>",
    "Engine.Run(",
    "Engine.AdmitForkBranches(",
    "Engine.ResolveJoins(",
    "Engine.ResolvePartitions(",
    "Engine.CutForDeferredForkAdmission(",
    "Engine.ReplaceToken(",
)


def allocation_group(site):
    """Assign one nearest recognized stack frame to a disjoint traffic group."""
    if site.startswith("Cohesive.Execution.ExecutionSourceMap."):
        return "sourceMap"
    if site.startswith(INTERPRETER):
        # MoveNext includes the compiler's state-machine number, which changes across builds.
        if site.removeprefix(INTERPRETER).startswith(SCHEDULER_SITES):
            return "scheduler"
        return "interpreter"
    if site.startswith("Cohesive.Transitions."):
        return "transitions"
    if site.startswith("Npgsql."):
        return "npgsql"
    return "other"


def profile_summary(folder, probe, revision):
    """Validate marked profiles and report exclusive sampled bytes per placement."""
    records = read_trials(folder, matrix.READERS)
    if any(
        len({r[key] for r in records.values()}) != 1 for key in ("client", "analyzer")
    ):
        raise ValueError("Unmatched placement profile binaries")
    result = {}
    for arm, record in records.items():
        if (
            record["reader"] != arm
            or record["count"] != matrix.PROFILE_CALLS
            or record["clients"] != 8
            or record["skus"] != 8
            or record["sdk"] != revision
            or record["patch"] != sha(probe / "profile.patch")
            or record["sources"] != matrix.sources(probe / "matrix")
            or record["allocated"] <= 0
            or any(
                not re.fullmatch("[0-9a-f]{64}", record[key])
                for key in ("client", "analyzer")
            )
        ):
            raise ValueError("Changed placement profile inputs")
        sites = record["sites"]
        traffic = checked_traffic(sites, record["allocated"])
        # The analyzer keeps one nearest recognized frame per tick, so these groups
        # are disjoint. Weight approximates allocation traffic, not object size.
        groups = Counter()
        for site in sites:
            groups[allocation_group(site["site"])] += site["weight"]
        result[arm] = {
            "bytes": record["allocated"] / record["count"],
            "samples": sum(site["samples"] for site in sites),
            "coverage": traffic / record["allocated"],
            "sampledBytesPerOrder": {
                k: v / record["count"] for k, v in sorted(groups.items())
            },
        }
    return {
        "sdk": revision,
        "profiles": result,
        "hashes": {arm: sha(folder / f"{arm}.json.gz") for arm in matrix.READERS},
    }


# Each row identifies a timing archive, the reference run of the same SDK, and
# any separately collected diagnostic processes. Repeats keep their own raw hashes.
RUNS = (
    ("native", "native", ("profile",)),
    ("repeat", "native", ()),
    ("resumed", "resumed", ("profile", "profile-repeat")),
    ("resumed-repeat", "resumed", ()),
    ("prepared", "prepared", ("profile",)),
)


def replay_study(probe):
    """Require common runtimes, independent trials and matching profiles for every SDK."""
    runs = {name: replay(probe / name, probe / "matrix") for name, _, _ in RUNS}
    revisions = {reference: runs[reference]["sdk"] for _, reference, _ in RUNS}
    if len(set(revisions.values())) != len(revisions) or any(
        runs[name]["sdk"] != revisions[reference]
        or runs[name]["runtime"] != runs["native"]["runtime"]
        for name, reference, _ in RUNS
    ):
        raise ValueError("Unmatched order placement revisions or runtimes")
    files = [
        digest
        for name in runs
        for digest in read_json(probe / name / "inputs.json")["trials"].values()
    ]
    if len(set(files)) != len(files):
        raise ValueError("Reused placement trials")
    for name, _, diagnostics in RUNS:
        for diagnostic in diagnostics:
            folder = probe / name / diagnostic
            if profile_summary(folder, probe, runs[name]["sdk"]) != read_json(
                folder / "summary.json"
            ):
                raise ValueError("Stale placement allocation profile")
    return runs


def main():
    """Replay the checked-in study or collect in a fresh directory with a pinned SDK."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path, help="Order placement probe directory")
    parser.add_argument(
        "--sdk", type=Path, help="SDK Git checkout for fresh collection"
    )
    parser.add_argument("--revision", help="SDK commit to export")
    parser.add_argument("--work", type=Path, help="New disposable collection directory")
    parser.add_argument(
        "--profile",
        action="store_true",
        help="Collect marked allocation stacks separately from timing",
    )
    args = parser.parse_args()
    probe = args.probe.resolve()
    source = probe / "matrix"
    if (
        not args.profile
        and args.work is None
        and args.sdk is None
        and args.revision is None
    ):
        for name, result in replay_study(probe).items():
            print(
                f"Verified {name} with {result['placements']:,} placements on {result['sdk']}"
            )
        return
    if not args.work or not args.sdk or not args.revision:
        parser.error("Fresh runs require --work, --sdk and --revision together")
    work = args.work.resolve()
    if work.is_relative_to(probe):
        parser.error("Use a disposable directory outside the probe")
    work.mkdir()
    if args.profile:
        revision = capture(
            "git",
            "rev-parse",
            "--verify",
            "--end-of-options",
            f"{args.revision}^{{commit}}",
            cwd=args.sdk.resolve(),
        )
        folder = collect_profiles(probe, args.sdk.resolve(), work, revision)
        result = profile_summary(folder, probe, revision)
        print(
            f"Verified {matrix.PROFILE_CALLS:,} profiled placements per arm on {revision}"
        )
    else:
        folder = matrix.collect_trials(
            source, args.sdk.resolve(), work, args.revision, (), TRIALS
        )
        result = summarize(folder, source)
        print(f"Verified {result['placements']:,} placements on {result['sdk']}")
    dump(folder / "summary.json", result)


if __name__ == "__main__":
    main()
