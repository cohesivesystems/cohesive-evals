"""Measure shared-stock allocation traffic and isolate the process library under load."""

import argparse
import re
from collections import Counter
from pathlib import Path

from cohesive_evals import order_completion as completion
from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, checked_traffic, read_trials

STUDY = reduction.Comparison(
    completion.ADAPTER.candidate,
    "9a7cd9b0fe85bf15a86c89defbda82d6dd84ac12",
    patches=("allocations/worker.patch",),
)
WAVES = ("warm", "repeat")
COSTS = (placement.STORAGE, placement.VALUES, placement.TRACE_READS)
REVISIONS = {"before": STUDY.baseline, "after": STUDY.candidate}


def collect_warm(probe, sdk, work, baseline):
    """Run two complete rotations with only the process library and socket policy varied."""
    clients, manifest, _ = reduction.prepare_pair(
        probe, sdk, work / "workers", [baseline, work / "ordinary"], study=STUDY
    )
    for name in WAVES:
        root = work / name
        root.mkdir()
        completion.capture_warm(
            probe, root, clients, manifest, manifest["libraries"], STUDY
        )


def traffic_patches(probe):
    """Measure the single-gate shared-stock path between two EventPipe markers."""
    return (*gate.patches(probe, gate.RUNS[0]), probe / "allocations/traffic.patch")


def checked_profile(record, arm, revision, sources, provider):
    """Reject unpaired builds, incomplete handoffs and undersampled allocation traffic."""
    count = record["count"]
    if (
        record["reader"] != arm
        or record["sdk"] != revision
        or record["sources"] != sources
        or record["client"] != record["binaries"]["matrix.dll"]
        or record["binaries"]["Npgsql.dll"] != provider
        or any(
            not re.fullmatch("[0-9a-f]{64}", record[key])
            for key in ("client", "analyzer")
        )
        or (count, record["clients"], record["skus"]) != (matrix.PROFILE_CALLS, 8, 1)
        or (record["hints"], record["reads"]) != (count - 1, 1)
        or record["allocated"] <= 0
    ):
        raise ValueError("Invalid shared-stock profile")
    sites = record["sites"]
    return {
        "bytes": record["allocated"] / count,
        "coverage": checked_traffic(sites, record["allocated"]) / record["allocated"],
        "samples": sum(site["samples"] for site in sites),
    }


def profile(probe, folder, revision, provider):
    """Subtract the matched C# allocation samples by nearest frame namespace and by type."""
    sources = matrix.sources(probe / "matrix", traffic_patches(probe))
    records = read_trials(folder, matrix.READERS)
    if any(
        records["sdk"][key] != records["csharp"][key]
        for key in ("analyzer", "binaries")
    ):
        raise ValueError("Mismatched allocation binaries")
    result = {}
    groups = Counter()
    types = Counter()
    for arm, record in records.items():
        result[arm] = checked_profile(record, arm, revision, sources, provider)
        result[arm]["sha256"] = sha(folder / f"{arm}.json.gz")
        # Keep negative differences. C# can allocate more in a given provider frame.
        for site in record["sites"]:
            weight = site["weight"] if arm == "sdk" else -site["weight"]
            frame = site["site"]
            namespace = (
                ".".join(frame.split(".")[:2])
                if frame.startswith("Cohesive.")
                else frame.partition(".")[0]
            )
            groups[namespace] += weight
            types[site["type"]] += weight
    return {
        "sdkRevision": revision,
        "orders": len(records) * matrix.PROFILE_CALLS,
        **result,
        "excessBytes": result["sdk"]["bytes"] - result["csharp"]["bytes"],
        "sampledExcessByNamespace": {
            k: n / matrix.PROFILE_CALLS for k, n in groups.most_common()
        },
        "sampledObserverSuspensions": sum(
            n
            for name, n in types.items()
            if "EphemeralProcessExecutor+ObservedHost+<" in name
        )
        / matrix.PROFILE_CALLS,
        "leadingExcessTypes": {
            k: n / matrix.PROFILE_CALLS for k, n in types.most_common(12)
        },
    }


def check_evidence(reports):
    """Require matching process and transition payloads on identical diagnostic runtimes."""
    for kind in COSTS:
        before, after = (reports[f"{label}-{kind.name}"] for label in REVISIONS)
        fields = ["runtime", "version", "postgres"]
        if kind == placement.STORAGE:
            fields.extend(("events", "evidence"))
        if kind == placement.TRACE_READS:
            fields.extend(("evidence", "first", "again"))
        if any(before[key] != after[key] for key in fields):
            raise ValueError(f"Changed execution evidence or runtime for {kind.name}")


def combined(reports):
    """Pool independent launch ratios, keeping large and small timing runs separate."""
    launches = {
        (wave, name): row
        for wave in WAVES
        for name, row in reports[wave]["launches"].items()
    }
    return {
        "orders": sum(reports[wave]["orders"] for wave in WAVES),
        "launches": len(launches),
        "ratios": completion.warm_ratios(launches),
    }


def replay(probe):
    """Rebuild diagnostics and outcomes, tying each loaded library to an outcome build."""
    root = probe / "allocations"
    control = read_json(probe / "completion/handoff/inputs.json")
    provider = control["binaries"]["Npgsql.dll"]
    diagnostics = {}
    for label, revision in REVISIONS.items():
        diagnostics[label] = profile(probe, root / label, revision, provider)
        for kind in COSTS:
            name = f"{label}-{kind.name}"
            diagnostics[name] = placement.cost_summary(
                root / name, probe, revision, kind
            )
    check_evidence(diagnostics)
    for name, report in diagnostics.items():
        if report != read_json(root / name / "summary.json"):
            raise ValueError(f"Stale diagnostic report {name}")

    gate.verify_conflict(probe, root / "force-conflict", revision=STUDY.candidate)
    reports = {}
    builds = {}
    runs = [(run.name, run) for run in gate.RUNS]
    for name, run in (*runs, *completion.inline_runs()):
        manifest = read_json(root / name / "inputs.json")
        expected = list(completion.environment("1")) if name != run.name else []
        binaries = manifest["binaries"]
        if (
            binaries != builds.setdefault(run.trace, binaries)
            or binaries["Npgsql.dll"] != provider
            or manifest.get("environment", []) != expected
        ):
            raise ValueError("Changed outcome binaries or socket configuration")
        reports[name] = gate.summarize(
            probe, root / name, run, revision=STUDY.candidate
        )

    originals = {"baseline": control["binaries"], "candidate": builds[False]}
    inputs = reduction.paired_inputs(probe, originals, STUDY)
    driver = read_json(root / WAVES[0] / "inputs.json")["binaries"]["matrix.dll"]
    if control["sdk"] != STUDY.baseline or not re.fullmatch("[0-9a-f]{64}", driver):
        raise ValueError("Unexpected warm control or worker")
    inputs["binaries"] = {**control["binaries"], "matrix.dll": driver}
    for name in WAVES:
        reports[name] = completion.warm_report(
            probe, root / name, inputs, inputs["libraries"], STUDY
        )
    reduction.verify_trials(root, reports)
    if combined(reports) != read_json(root / "combined.json"):
        raise ValueError("Stale warm comparison")
    return reports


def collect(probe, sdk, work):
    """Build pinned SDKs in a fresh tree and keep instrumented clients outside timing."""
    work.mkdir()
    provider = read_json(probe / "completion/handoff/inputs.json")["binaries"][
        "Npgsql.dll"
    ]
    diagnostics = {}
    for label, revision in REVISIONS.items():
        target = work / label
        target.mkdir()
        folder = placement.collect_profiles(
            probe, sdk, target, revision, patches=traffic_patches(probe)
        )
        dump(folder / "summary.json", profile(probe, folder, revision, provider))
        for kind in COSTS:
            name = f"{label}-{kind.name}"
            target = work / name
            target.mkdir()
            folder = placement.collect_costs(probe, sdk, target, revision, kind)
            diagnostics[name] = placement.cost_summary(folder, probe, revision, kind)
            dump(folder / "summary.json", diagnostics[name])
    check_evidence(diagnostics)
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, STUDY.baseline, baseline / "sdk")
    build(probe / "matrix", baseline, patch=gate.patches(probe, gate.RUNS[0]))
    gate.collect_timing(probe, sdk, work, STUDY.candidate)
    completion.collect_inline(probe, work, STUDY.candidate)
    collect_warm(probe, sdk, work, baseline)
    dump(
        work / "combined.json",
        combined(
            {name: read_json(work / name / "results/summary.json") for name in WAVES}
        ),
    )


def main():
    """Replay saved evidence by default or collect both SDKs in a new scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} timed allocation study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
