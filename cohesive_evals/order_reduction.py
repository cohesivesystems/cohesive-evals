"""Attribute serialized order costs and compare paired process reducers on one stock row."""

import argparse
import re
from pathlib import Path
from statistics import median
from typing import NamedTuple

from cohesive_evals import order_contention as crossover
from cohesive_evals import order_handoff as gate
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import basket_variability, matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, read_trials
from cohesive_evals.paired import TRIALS

REVISION = "dc3ab6e92e236f8831108d7c1db98b1687f9dd62"
PROFILES = {
    "profile": ("spans", gate.REVISION),
    "deep": ("nested", gate.REVISION),
    "after": ("nested", REVISION),
}
INTERVALS = (
    "Attempt",
    "Reducer",
    "Coordination",
    "Evaluate",
    "Validate",
    "Reads",
    "Writes",
    "Prepare",
    "Commit",
)
METRICS = ("p50Us", "p99Us", "ordersPerSecond", "bytes")


def components(span, ticks, sdk, nested):
    """Separate provider calls and host work, rejecting overlap and incomplete operations."""
    if (span["ReadCalls"], span["WriteCalls"]) != (2, 4) or any(
        type(value) is not int or value < 0 for value in span.values()
    ):
        raise ValueError("Invalid execution counters")
    total = span["Attempt"]
    if total + span["Wait"] > ticks or not total or bool(span["Prepare"]) != sdk:
        raise ValueError("Invalid measured transaction")
    # Scopes nest. Never subtract creation from the total a second time.
    result = {
        key: span[key] for key in ("Open", "Reads", "Writes", "Commit", "Prepare")
    }
    result["Other"] = total - sum(result.values())
    result["Insert"] = span["Insert"]
    result["Update"] = span["Writes"] - span["Insert"]
    result["Attempt"] = total
    result["Wait"] = span["Wait"]
    if nested and sdk:
        result["Reducer"] = span["Reduce"] - span["Host"]
        result["Coordination"] = result["Reducer"] - span["Evaluate"] - span["Validate"]
        result["HostOther"] = (
            span["Host"] - span["Reads"] - span["Writes"] - span["Prepare"]
        )
        result["Projection"] = span["Prepare"] - span["Decision"]
        result["Boundary"] = (
            total - span["Open"] - span["Reduce"] - span["Evidence"] - span["Commit"]
        )
        result.update(
            {
                key: span[key]
                for key in (
                    "Evaluate",
                    "Validate",
                    "Decision",
                    "Evidence",
                    "Decode",
                    "Bind",
                )
            }
        )
    if min(result.values()) < 0:
        raise ValueError("Overlapping execution counters")
    return result


def profile(probe, folder, spec):
    """Measure median per-order intervals within each matching batch of gated clients."""
    label, revision = spec
    patches = (
        *gate.patches(probe, gate.RUNS[0]),
        probe / f"{label}.patch",
        probe / f"{label}-sdk.patch",
    )
    trials = matrix.verified_trials(folder, probe / "matrix", patches, TRIALS)
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    first = trials[TRIALS[0]]
    if (
        read_json(folder / "inputs.json")["sdk"] != revision
        or first["postgresImage"] != runtime["postgres"]
        or first["runtimes"] != runtime["dotnet"]
    ):
        raise ValueError("Unexpected profile runtime")
    batches = {arm: [] for arm in matrix.READERS}
    for index, trial in enumerate(TRIALS):
        data = trials[trial]
        # Validate the entire schedule before considering the instrumented subset.
        list(gate.policies(data, index, gate.RUNS[0]))
        for row in data["samples"]:
            spans = row["spans"]
            if not row["handoff"] or row["name"] != "contended":
                if spans is not None:
                    raise ValueError("Unexpected parallel measurements")
                continue
            arm = row["arm"]
            records = [
                components(span, tick, arm == "sdk", label == "nested")
                for span, tick in zip(spans, row["ticks"], strict=True)
            ]
            batches[arm].append(
                {key: median(r[key] for r in records) / 1000 for key in records[0]}
            )
    sdk, raw = batches["sdk"], batches["csharp"]
    report = {key: {"sdkUs": median(r[key] for r in sdk)} for key in sdk[0]}
    for key in raw[0]:
        report[key].update(
            csharpUs=median(r[key] for r in raw),
            pairedDeltaUs=median(
                x[key] - y[key] for x, y in zip(sdk, raw, strict=True)
            ),
        )
    return {
        "sdk": revision,
        "orders": sum(len(t["samples"]) * matrix.COUNT for t in trials.values()),
        "instrumented": len(sdk) * matrix.COUNT * 2,
        "times": report,
    }


class Comparison(NamedTuple):
    """Identify both revisions, the one exchanged library and the worker reporting its hash."""

    baseline: str
    candidate: str
    library: str = crossover.LIBRARY
    digest_field: str = "processes"
    patches: tuple[str, ...] = ()
    timed: bool = False

    @property
    def revisions(self):
        """Map the fixed control and candidate roles to pinned source commits."""
        return {"baseline": self.baseline, "candidate": self.candidate}


REDUCER = Comparison(gate.REVISION, REVISION)
TRACED = REDUCER._replace(patches=("reducer-timed.patch",), timed=True)


def layouts(study):
    """Alternate the duplicated library and cross over all six worker schedules."""
    for name, index, duplicate in basket_variability.launches(tuple(study.revisions)):
        yield name, index, duplicate, False


def driver_patches(probe, study):
    """Keep interval tracing separate from uninstrumented end-to-end comparisons."""
    patches = (probe / "contention.patch", probe / "reducer.patch")
    return (*patches, *(probe / name for name in study.patches))


def paired_inputs(probe, builds, study):
    """Bind the matched worker to the exact two native libraries."""
    patches = driver_patches(probe, study)
    if study.timed:
        patches += (probe / "nested-sdk.patch",)
    return {
        "sources": matrix.sources(probe / "matrix", patches),
        "sdk": study.revisions,
        "libraries": {key: build[study.library] for key, build in builds.items()},
        "linux": matrix.IMAGE,
        "postgres": matrix.POSTGRES,
    }


def prepare_pair(probe, sdk, work, originals, *, study=REDUCER):
    """Replace one library on top of one common control build and driver."""
    work.mkdir()
    driver = work / "driver"
    driver.mkdir()
    export_sdk(sdk, study.baseline, driver / "sdk")
    if study.timed:
        matrix.run("git", "apply", probe / "nested-sdk.patch", cwd=driver / "sdk")
    dll = build(
        probe / "matrix",
        driver,
        patch=driver_patches(probe, study),
    )
    clients = crossover.stage(
        dll, originals, work, study.revisions, library=study.library
    )
    builds = {
        key: matrix.binaries(matrix.build_output(root / "matrix"))
        for key, root in zip(study.revisions, originals, strict=True)
    }
    manifest = paired_inputs(probe, builds, study)
    manifest["binaries"] = matrix.binaries(clients["baseline"])
    for key, client in clients.items():
        if matrix.binaries(client) != {
            **manifest["binaries"],
            study.library: manifest["libraries"][key],
        }:
            raise ValueError("Unexpected worker dependencies")
    return clients, manifest, builds


def collect_pairs(probe, sdk, work, originals, *, study=REDUCER, extra_passes=()):
    """Run the paired workers, repeating uninstrumented measurements independently."""
    clients, manifest, builds = prepare_pair(probe, sdk, work, originals, study=study)
    capture_pairs(probe, work, clients, manifest, builds, study=study)
    if not study.timed:
        reports = [read_json(work / "results/summary.json")]
        for name in ("repeat", *extra_passes):
            repeat = work.parent / name
            repeat.mkdir()
            capture_pairs(probe, repeat, clients, manifest, builds, study=study)
            reports.append(read_json(repeat / "results/summary.json"))
        dump(work.parent / "combined.json", combined(*reports))


def capture_pairs(probe, work, clients, manifest, builds, *, study):
    """Launch fresh worker trios and databases without rebuilding the measured binaries."""
    folder = work / "results"
    folder.mkdir()
    crossover.capture_launches(work, clients, manifest, folder, {}, layouts(study))
    dump(folder / "summary.json", direct(probe, folder, builds, study=study))


def direct(probe, folder, builds, *, study=REDUCER):
    """Check loaded assemblies, schedules and revision sources before paired estimation."""
    inputs = read_json(folder / "inputs.json")
    names = [name for name, *_ in layouts(study)]
    hashes = {name + ".json.gz": sha(folder / (name + ".json.gz")) for name in names}
    expected = paired_inputs(probe, builds, study)
    binary = inputs["binaries"]
    if (
        inputs != {**expected, "binaries": binary, "trials": hashes}
        or binary != {**builds["baseline"], "matrix.dll": binary["matrix.dll"]}
        or not re.fullmatch("[0-9a-f]{64}", binary["matrix.dll"])
        or binary["matrix.dll"] == builds["baseline"]["matrix.dll"]
        or len(set(expected["libraries"].values())) != 2
        or len(set(hashes.values())) != len(names)
    ):
        raise ValueError("Changed crossover inputs")
    return paired_report(probe, folder, inputs, study)


def paired_report(probe, folder, inputs, study, *, expected=None):
    """Check worker identities and paired outcomes for a verified build or scheduling study."""
    names = [name for name, *_ in layouts(study)]
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    trials = read_trials(folder, names)
    pairs = {}
    reports = {}
    for name, index, duplicate, profile_enabled in layouts(study):
        data = trials[name]
        for field, settings in (expected or {}).items():
            for arm, role in crossover.layout(duplicate, study.revisions).items():
                if data["ready"][arm].get(field) != settings[role]:
                    raise ValueError(f"Wrong worker setting for {field}")
        batches = crossover.checked_batches(
            data,
            index,
            duplicate,
            profile_enabled,
            inputs,
            runtime,
            revisions=study.revisions,
            coordinated=True,
            digest_field=study.digest_field,
        )
        for row in data["samples"]:
            if not gate.handoffs(row, 1)[0]:
                raise ValueError("Expected queued revisions")
            if study.timed and row["round"] >= 0:
                records = [
                    components(span, tick, True, True)
                    for span, tick in zip(row["spans"], row["ticks"], strict=True)
                ]
                metrics = batches[row["arm"]][row["round"]]
                for key in INTERVALS:
                    metrics[key] = median(item[key] for item in records) / 1000
        reports[name] = crossover.compare_launch(
            batches,
            duplicate,
            baseline="baseline",
            batch_metrics=(*METRICS, *INTERVALS) if study.timed else METRICS,
        )
        pairs.setdefault(index, []).append(reports[name])
    return {
        "orders": len(names)
        * len(crossover.ORDERS)
        * len(crossover.ARMS)
        * matrix.COUNT,
        "launches": reports,
        "paired": crossover.paired(list(pairs.values())),
    }


def combined(first, repeat, *additional):
    """Weight all uninstrumented launch pairs equally, retaining direction counts."""
    result = {}
    for key in first["paired"]:
        ratios = [
            ratio
            for run in (first, repeat, *additional)
            for ratio in run["paired"][key]["byPair"]
        ]
        result[key] = {
            "candidateOverControl": median(ratios),
            "belowControl": sum(value < 1 for value in ratios),
            "pairs": len(ratios),
        }
    return result


def collect(probe, sdk, work):
    """Build the two pinned exports, fresh scheduled timings, diagnostics and direct pairs."""
    work.mkdir()
    source = probe / "matrix"
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, gate.REVISION, baseline / "sdk")
    build(source, baseline, patch=gate.patches(probe, gate.RUNS[0]))
    gate.collect_timing(probe, sdk, work, REVISION)
    for name, (label, revision) in PROFILES.items():
        root = work / name
        root.mkdir()
        folder = matrix.collect_trials(
            source,
            sdk,
            root,
            revision,
            (*gate.patches(probe, gate.RUNS[0]), probe / f"{label}.patch"),
            TRIALS,
            "1",
            "False",
            sdk_patches=(probe / f"{label}-sdk.patch",),
        )
        dump(folder / "summary.json", profile(probe, folder, PROFILES[name]))
    collect_pairs(probe, sdk, work / "paired", [baseline, work / "ordinary"])
    collect_pairs(
        probe, sdk, work / "intervals", [work / "deep", work / "after"], study=TRACED
    )


def replay_comparison(probe, root, study, baseline):
    """Verify the native policies and compare one exchanged library across both passes."""
    gate.verify_conflict(probe, root / "force-conflict", revision=study.candidate)
    reports = {}
    builds = {}
    for run in gate.RUNS:
        folder = root / run.name
        reports[run.name] = gate.summarize(probe, folder, run, revision=study.candidate)
        binaries = read_json(folder / "inputs.json")["binaries"]
        if binaries != builds.setdefault(run.trace, binaries):
            raise ValueError("Changed timing builds")
    control = read_json(baseline / "inputs.json")
    if control["sdk"] != study.baseline:
        raise ValueError("Changed baseline revision")
    ordinary = {"baseline": control["binaries"], "candidate": builds[False]}
    for name in ("paired", "repeat"):
        reports[name] = direct(probe, root / name, ordinary, study=study)
    if (
        read_json(root / "paired/inputs.json")["binaries"]
        != read_json(root / "repeat/inputs.json")["binaries"]
    ):
        raise ValueError("Worker changed between uninstrumented comparisons")
    return reports


def verify_trials(root, reports):
    """Reject stale summaries and accidental reuse of trials across a study."""
    hashes = set()
    for name, result in reports.items():
        folder = root / name
        if result != read_json(folder / "summary.json"):
            raise ValueError(f"Stale placement report {name}")
        for digest in read_json(folder / "inputs.json")["trials"].values():
            if digest in hashes:
                raise ValueError("Duplicate placement trial")
            hashes.add(digest)


def verify_reports(root, reports, *, extra_passes=()):
    """Check archived trials and the paired comparison derived from them."""
    verify_trials(root, reports)
    passes = [reports[name] for name in ("paired", "repeat", *extra_passes)]
    if combined(*passes) != read_json(root / "combined.json"):
        raise ValueError("Stale combined comparison")


def replay(probe):
    """Recompute timing, attribution, and isolated comparisons with shared provenance."""
    root = probe / "reducer"
    reports = replay_comparison(probe, root, REDUCER, probe / "handoff")
    for name, spec in PROFILES.items():
        reports[name] = profile(probe, root / name, spec)
    reports["intervals"] = direct(
        probe,
        root / "intervals",
        {
            key: read_json(root / name / "inputs.json")["binaries"]
            for key, name in zip(TRACED.revisions, ("deep", "after"), strict=True)
        },
        study=TRACED,
    )
    verify_reports(root, reports)
    return reports


def main():
    """Replay by default or collect both revisions from an SDK checkout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} reducer study orders"
        )
    elif args.work and args.sdk and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
