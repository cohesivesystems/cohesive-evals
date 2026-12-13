"""Collect correlated 32-client wait measurements in separate diagnostic builds."""

import argparse
import gzip
import json
import shutil
from math import ceil
from pathlib import Path
from statistics import mean

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import ADAPTER, REGISTRY
from cohesive_evals.order_details.load import (
    Load,
    concurrent,
    concurrent_summary,
    expected_hosts,
    trace_summary,
    traces,
)
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "tail"
LONG = Load((32,), 8192, 12)
TRACE = Load((32,), 4096, 6)
BASELINE = HERE / "allocation/serial"
CLIENT = HERE / "allocation/Client"


def build_profile(work, sdk):
    """Add measurement points in clean exports and clone one SDK host for the worker control."""
    import prepare

    study = "allocation"
    source = prepare.build_inputs(work, sdk, study)
    prepare.stage_files(work, REGISTRY[study].build)
    adapter = source / "src/adapters/Cohesive.Adapters.Postgres"
    run("git", "apply", SOURCE / "sdk.patch", cwd=adapter)
    shutil.copy2(SOURCE / "TailTiming.cs.in", adapter / "TailTiming.cs")
    hosts = expected_hosts(BASELINE)
    labels = ("conventional", "scratch")
    for label in labels:
        prepare.build_service(work, study, label, source)
        service = work / "conditions" / label
        project = service / prepare.PROJECT
        run("git", "apply", SOURCE / "program.patch", cwd=project.parent)
        if label == "conventional":
            run("git", "apply", SOURCE / "control.patch", cwd=project.parent)
            shutil.copy2(SOURCE / "TailTiming.cs.in", project.parent / "TailTiming.cs")
        run(
            "dotnet",
            "build",
            project,
            "--no-restore",
            *prepare.BUILD,
            cwd=service,
            timeout=300,
        )
        hosts[label]["binaries"] = {
            f.name: sha(f) for f in sorted((service / prepare.BIN).glob("*.dll"))
        }
    conditions = work / "conditions"
    shutil.copytree(conditions / "scratch", conditions / "workers")
    return {**{label: hosts[label] for label in labels}, "workers": hosts["scratch"]}


def probe_hashes():
    """Identify only diagnostic changes, excluding all collected measurements."""
    return {
        path.name: sha(path)
        for path in sorted(SOURCE.iterdir())
        if path.suffix in (".in", ".patch")
    }


def profile(work, sdk):
    """Run the same ordered schedule for both defaults and a minimum-worker control."""
    work.mkdir()
    hosts = build_profile(work, sdk)
    dump(
        work / "inputs.json",
        {
            "sdk": read_json(work / "sdk.json"),
            "probes": probe_hashes(),
            "binaries": {label: host["binaries"] for label, host in hosts.items()},
        },
    )
    concurrent(work, work, hosts, CLIENT, TRACE, patch=SOURCE / "client.patch")
    folder = work / "concurrent"
    dump(folder / "summary.json", concurrent_summary(folder, hosts, TRACE))
    shutil.copy2(work / "inputs.json", folder / "inputs.json")
    dump(folder / "stages.json", stage_summary(folder))


def percentile(values):
    """Nearest-rank p99 used for both full trials and the per-batch selection."""
    return sorted(values)[ceil(len(values) * 0.99) - 1]


def segments(total, row, frequency):
    """Validate same-host monotonic timestamps and recover the response interval."""
    if (
        len(row) != 13
        or min(row[:11]) < 0
        or sum(row[:6]) > total
        or row[8] not in (0, 1)
        or row[9] not in (0, 1)
        or row[-1] < 0
    ):
        raise ValueError("Inconsistent request timestamps")
    return [value * 1e6 / frequency for value in (*row[:6], total - sum(row[:6]))]


def describe(events):
    """Report additive means over the same requests, alongside independent queue samples."""
    columns = ("entry", "setup", "dispatch", "await", "rows", "finish", "response")
    means = {
        k: mean(values)
        for k, values in zip(columns, zip(*(v for v, _ in events)), strict=True)
    }
    waits = [r[11] for _, r in events if r[11]]
    return {
        "count": len(events),
        "meanUs": means,
        "meanTotalUs": sum(means.values()),
        "awaitShare": means["await"] / sum(means.values()),
        "sync": sum(r[9] for _, r in events),
        "switched": sum(r[8] for _, r in events),
        "meanWorkers": mean(r[7] for _, r in events),
        "meanPending": mean(r[6] for _, r in events),
        "serverPause": sum(r[10] > 0 for _, r in events),
        "clientPause": sum(r[12] > 0 for _, r in events),
        "queueSent": len(waits),
        "queueOutstanding": sum(v < 0 for v in waits),
        "queueCompletedP99Us": percentile([v for v in waits if v > 0])
        if any(v > 0 for v in waits)
        else None,
    }


def diagnostic_hosts(folder):
    """Check the pinned export, probe hashes and identical SDK control binaries."""
    inputs = read_json(folder / "inputs.json")
    originals = expected_hosts(BASELINE)
    binaries = inputs["binaries"]
    if (
        inputs["sdk"] != read_json(BASELINE / "sdk.json")
        or inputs["probes"] != probe_hashes()
        or tuple(binaries) != ("conventional", "scratch", "workers")
        or binaries["scratch"] != binaries["workers"]
        or binaries["scratch"][ADAPTER] == originals["scratch"]["binaries"][ADAPTER]
    ):
        raise ValueError("Unexpected diagnostic inputs")
    hosts = {}
    for label, bins in binaries.items():
        base = originals["scratch" if label == "workers" else label]
        if bins["Npgsql.dll"] != base["binaries"]["Npgsql.dll"]:
            raise ValueError("Unexpected provider")
        hosts[label] = {**base, "binaries": bins}
    return hosts


def stage_summary(folder):
    """Select each batch's slowest one percent before averaging its component timings."""
    hosts = diagnostic_hosts(folder)
    if concurrent_summary(folder, hosts, TRACE) != read_json(folder / "summary.json"):
        raise ValueError("Stale diagnostic summary")
    result = {}
    for label in hosts:
        events = []
        slow = []
        for trial in TRIALS:
            with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
                data = json.load(stream)
            frequency = data["frequency"]
            for b in data["observations"]:
                if b["label"] != label:
                    continue
                cutoff = percentile(b["ticks"])
                for total, row in zip(b["ticks"], b["stages"], strict=True):
                    spans = segments(total, row, frequency)
                    # Negative delays indicate the sampled item had not run when headers started.
                    point = spans, [*row[:11], row[11] * 1e6 / frequency, row[12]]
                    events.append(point)
                    if total >= cutoff:
                        slow.append(point)
        result[label] = {"all": describe(events), "tail": describe(slow)}
    return result


def sensitivity(folder, labels):
    """Compare matched batch p99s to nearest-rank tails of all requests, by trial."""
    result = {}
    pooled = {label: [] for label in labels}
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        trial_data = {}
        for label in labels:
            batches = [
                b["ticks"]
                for b in data["observations"]
                if b["label"] == label and b["concurrency"] == 32
            ]
            pooled[label].extend(
                v * 1e6 / data["frequency"] for b in batches for v in b
            )
            trial_data[label] = {
                "batchP99Us": [
                    percentile(b) * 1e6 / data["frequency"] for b in batches
                ],
                "combinedP99Us": percentile([v for b in batches for v in b])
                * 1e6
                / data["frequency"],
            }
        result[trial] = trial_data
    result["allP99Us"] = {label: percentile(values) for label, values in pooled.items()}
    return result


def sensitivity_report(root):
    """Hold the requests fixed while varying the granularity of the percentile."""
    previous = ("conventional", "scratch")
    return {
        "original": sensitivity(BASELINE / "concurrent", previous),
        "baseline": sensitivity(root / "baseline", previous),
        "mixed": sensitivity(root / "mixed", (*previous, "recycled")),
        "long": sensitivity(root / "long", (*previous, "recycled")),
    }


def verify(root):
    """Replay both historical controls, the diagnostic markers and both final load schedules."""
    original = expected_hosts(BASELINE)
    current = expected_hosts(root / "serial", "async-state")
    for path, hosts, load in (
        (BASELINE / "concurrent", original, Load()),
        (root / "baseline", original, LONG),
        (root / "mixed", current, Load()),
        (root / "long", current, LONG),
    ):
        if concurrent_summary(path, hosts, load) != read_json(path / "summary.json"):
            raise ValueError(f"Stale concurrent comparison {path}")
    if sensitivity_report(root) != read_json(root / "sensitivity.json"):
        raise ValueError("Stale aggregation check")
    stages = root / "diagnostic"
    if stage_summary(stages) != read_json(stages / "stages.json"):
        raise ValueError("Stale stage timings")
    if trace_summary(root / "traces", current) != read_json(
        root / "traces/summary.json"
    ):
        raise ValueError("Stale allocation profile")


def main():
    """Run a named study outside the checkout or replay the complete archive offline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        type=Path,
        help="Fresh study workspace, or archive for offline verification",
    )
    parser.add_argument(
        "--study", choices=("baseline", "diagnostic", "long", "mixed", "traces")
    )
    parser.add_argument(
        "--prepared", type=Path, help="Completed serial run including release binaries"
    )
    parser.add_argument(
        "--sdk",
        type=Path,
        help="Local SDK repository for the separate diagnostic build",
    )
    args = parser.parse_args()
    work = args.folder.resolve()
    if args.study is None:
        verify(work)
        print(
            "Verified 32-client samples, diagnostic stages, load sweep and allocations"
        )
        return
    if work.is_relative_to(HERE.parents[3]):
        parser.error("Choose an external work directory")
    if args.study == "diagnostic":
        if not args.sdk:
            parser.error("Specify --sdk for diagnostics")
        profile(work, args.sdk.resolve())
        return
    if not args.prepared:
        parser.error("Supply the completed --prepared serial workspace")
    root = args.prepared.resolve()
    hosts = expected_hosts(
        root / "results", "allocation" if args.study == "baseline" else "async-state"
    )
    work.mkdir()
    if args.study == "traces":
        traces(root, work, hosts, HERE / "cpu/Stacks")
        folder = work / "traces"
        summary = trace_summary(folder, hosts)
    else:
        load = Load() if args.study == "mixed" else LONG
        concurrent(root, work, hosts, CLIENT, load)
        folder = work / "concurrent"
        summary = concurrent_summary(folder, hosts, load)
    dump(folder / "summary.json", summary)


if __name__ == "__main__":
    main()
