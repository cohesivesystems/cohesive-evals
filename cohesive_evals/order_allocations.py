"""Measure shared-stock allocation traffic and isolate individual SDK libraries under load."""

import argparse
import re
from collections import Counter
from enum import Enum, auto
from pathlib import Path
from statistics import median
from typing import NamedTuple

from cohesive_evals import order_completion as completion
from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, checked_traffic, read_trials

INTEGRATED = "6ec823d2a960ce13d67016d62769b51cb3ad6488"
WAVES = ("warm", "repeat")


def duplicates(inline):
    """Assign two workers per revision with the same socket setting in all roles."""
    return {
        name: (version, inline)
        for name, version in (
            ("old", "baseline"),
            ("new", "candidate"),
            ("oldCopy", "baseline"),
            ("newCopy", "candidate"),
        )
    }


class Detail(Enum):
    """Retain the original profile format for each published study."""

    SUMMARY = auto()
    STATE = auto()
    PROVIDER = auto()


class Study(NamedTuple):
    """Bind a published comparison to its control build and independent diagnostics."""

    folder: str
    control: str
    pair: reduction.Comparison
    costs: tuple[placement.CounterProbe, ...]
    detail: Detail = Detail.SUMMARY
    integrated: str | None = None
    controls: tuple[tuple[str, str], ...] = (("replicas", "1"),)
    baseline_only: tuple[placement.CounterProbe, ...] = ()
    reversed_waves: tuple[str, ...] = ()

    @property
    def waves(self):
        """Keep the original order and append any matched role reversals."""
        return WAVES + self.reversed_waves

    def design(self, wave):
        """Swap builds in each socket pair while keeping the batch order fixed."""
        if wave in self.reversed_waves:
            return {
                key: completion.WARM[key]
                for key in ("new", "old", "newInline", "oldInline")
            }
        if wave not in WAVES:
            raise ValueError(f"Unknown worker wave {wave}")
        return completion.WARM

    def counters(self, label):
        """Include diagnostic patches only on the revision they instrument."""
        return (*self.costs, *self.baseline_only) if label == "before" else self.costs

    @property
    def revisions(self):
        """Use stable archive labels regardless of which library changes."""
        return {"before": self.pair.baseline, "after": self.pair.candidate}


PROCESS = Study(
    "allocations",
    "completion/handoff",
    reduction.Comparison(
        completion.ADAPTER.candidate,
        "9a7cd9b0fe85bf15a86c89defbda82d6dd84ac12",
        patches=("allocations/worker.patch",),
    ),
    (placement.STORAGE, placement.VALUES, placement.TRACE_READS),
    integrated=INTEGRATED,
)
FIELDS = Study(
    "state-fields",
    "allocations/integrated/handoff",
    reduction.Comparison(
        INTEGRATED,
        "ce7652e2ee4d796e8664e3a274268083aa67fd05",
        library="Cohesive.dll",
        digest_field="model",
        patches=(*PROCESS.pair.patches, "state-fields/model.patch"),
    ),
    (
        placement.PROJECTION,
        placement.TRANSITION,
        placement.STORAGE,
        placement.TRACE_READS,
    ),
    detail=Detail.STATE,
    controls=(("replicas", "1"), ("replicas-default", "0")),
)
VALIDATION = Study(
    "validation-buffers",
    "state-fields/handoff",
    reduction.Comparison(
        FIELDS.pair.candidate,
        "3c6ff8f80da861c04a361b11b3dee7465599c67b",
        library="Cohesive.Transitions.dll",
        digest_field="transitions",
        patches=(*PROCESS.pair.patches, "validation-buffers/transitions.patch"),
    ),
    (placement.TRANSITION, placement.STORAGE, placement.TRACE_READS),
    detail=Detail.STATE,
    controls=FIELDS.controls,
    baseline_only=(placement.VALIDATION_ARRAYS,),
)
PROPERTIES = FIELDS._replace(
    folder="clr-properties",
    control="validation-buffers/handoff",
    pair=FIELDS.pair._replace(
        baseline=VALIDATION.pair.candidate,
        candidate="56ad2bafaa617e9ca151976c89cb42c77c30d708",
    ),
    baseline_only=(placement.PROJECTION_TRAFFIC,),
    reversed_waves=("reversed", "reversed-repeat"),
    controls=(*FIELDS.controls, ("default-repeat", "0"), ("default-confirm", "0")),
)
UPDATES = VALIDATION._replace(
    folder="transition-updates",
    control="clr-properties/handoff",
    pair=VALIDATION.pair._replace(
        baseline=PROPERTIES.pair.candidate,
        candidate="e1a339d44fd6c8b2b2dec3dfa58f7f7466a48d38",
    ),
    baseline_only=(placement.UPDATE_TRAFFIC,),
    reversed_waves=PROPERTIES.reversed_waves,
    controls=PROPERTIES.controls,
)
BINARY = UPDATES._replace(
    folder="binary-capabilities",
    control="transition-updates/handoff",
    pair=FIELDS.pair._replace(
        baseline=UPDATES.pair.candidate,
        candidate="47733634325e4bf1ce75a890f4a9db174af5f215",
    ),
    detail=Detail.PROVIDER,
    controls=(*UPDATES.controls, ("inline-repeat", "1"), ("inline-confirm", "1")),
    costs=(*UPDATES.costs, placement.BINARY_OPERATORS, placement.RUNTIME),
    baseline_only=(),
)
STUDIES = {
    study.folder: study
    for study in (PROCESS, FIELDS, VALIDATION, PROPERTIES, UPDATES, BINARY)
}


def replica_effects(launches):
    """Compare mean worker metrics per revision and report same-build spread separately."""
    result = {}
    for metric in (
        "pooledP99Ms",
        "ordersPerSecond",
        "bytesPerOrder",
        "batchP50Us",
        "batchP99Us",
    ):
        changes = []
        spread = []
        for rows in launches.values():
            pairs = [
                (rows[key][metric], rows[key + "Copy"][metric])
                for key in ("old", "new")
            ]
            # Both revisions have two independent workers and equal request counts.
            changes.append(sum(pairs[1]) / sum(pairs[0]))
            spread.extend(max(pair) / min(pair) - 1 for pair in pairs)
        result[metric] = {
            "newOverOld": median(changes),
            "byLaunch": changes,
            "medianDuplicateSpread": median(spread),
        }
    return result


def replica_report(probe, folder, inputs, pair, inline):
    """Hold socket scheduling fixed, verifying both copies of each library."""
    samples = completion.warm_samples(
        probe, folder, inputs, inputs["libraries"], pair, duplicates(inline)
    )
    return {**samples, "effects": replica_effects(samples["launches"])}


def collect_replicas(probe, work, clients, manifest, study):
    """Repeat the worker experiment with the socket policy fixed for all roles."""
    for name, inline in study.controls:
        root = work / name
        root.mkdir()
        folder = completion.capture_workers(
            root,
            clients,
            manifest,
            manifest["libraries"],
            study.pair,
            duplicates(inline),
        )
        dump(
            folder / "summary.json",
            replica_report(probe, folder, manifest, study.pair, inline),
        )


def collect_warm(probe, sdk, work, baseline, study):
    """Run all matched waves and retain the staged builds for duplicate controls."""
    clients, manifest, _ = reduction.prepare_pair(
        probe, sdk, work / "workers", [baseline, work / "ordinary"], study=study.pair
    )
    for name in study.waves:
        root = work / name
        root.mkdir()
        completion.capture_warm(
            probe,
            root,
            clients,
            manifest,
            manifest["libraries"],
            study.pair,
            study.design(name),
        )
    return clients, manifest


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


def profile(probe, folder, revision, provider, *, detail=Detail.SUMMARY):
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
    writers = Counter()
    methods = Counter()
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
            if site["type"] == "System.Text.Json.Utf8JsonWriter":
                writers[frame] += weight
            types[site["type"]] += weight
            if detail != Detail.SUMMARY and frame.startswith(
                ("Cohesive.Model.", "Cohesive.Transitions.")
            ):
                methods[frame.partition("(")[0]] += weight
    result = {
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

    if detail == Detail.PROVIDER:
        # Subtract like-for-like sampled frames, never subtract a sampled provider
        # estimate from the exact end-to-end process counter.
        result["sampledExcessOutsideNpgsql"] = (
            sum(groups.values()) - groups["Npgsql"]
        ) / matrix.PROFILE_CALLS
        result["sampledWriterSites"] = {
            frame: size / matrix.PROFILE_CALLS for frame, size in writers.most_common()
        }
    if detail != Detail.SUMMARY:
        # These are overlapping views. Never sum object-type and method estimates.
        result["stateMethods"] = {
            name: n / matrix.PROFILE_CALLS for name, n in methods.most_common()
        }
        result["fieldTypes"] = {
            name: n / matrix.PROFILE_CALLS
            for name, n in types.most_common()
            if "System.String,Cohesive.Model.ObservationValue]" in name
            or name == "Cohesive.Model.SmallObservationFields"
        }
    return result


def check_evidence(reports, study=PROCESS):
    """Require matching process and transition payloads on identical diagnostic runtimes."""
    for kind in study.baseline_only:
        instrumented = reports[f"before-{kind.name}"]
        # Match the instrumented export to the unmodified driver it patches.
        control = next(cost for cost in study.costs if cost.template == kind.template)
        reference = reports[f"before-{control.name}"]
        if any(
            instrumented[key] != reference[key] for key in ("sdk", "runtime", "version")
        ):
            raise ValueError(f"Mismatched {kind.name} diagnostic runtime")
    for kind in study.costs:
        before = reports[f"before-{kind.name}"]
        after = reports[f"after-{kind.name}"]
        fields = ["runtime", "version"]
        if kind.server_args is not None:
            fields.append("postgres")
        if kind == placement.STORAGE:
            fields.extend(("events", "evidence"))
        if kind == placement.TRACE_READS:
            fields.extend(("evidence", "first", "again"))
        if any(before[key] != after[key] for key in fields):
            raise ValueError(f"Changed execution evidence or runtime for {kind.name}")


def combined(reports, waves=WAVES):
    """Pool independent launch ratios, keeping large and small timing runs separate."""
    launches = {
        (wave, name): row
        for wave in waves
        for name, row in reports[wave]["launches"].items()
    }
    return {
        "orders": sum(reports[wave]["orders"] for wave in waves),
        "launches": len(launches),
        "ratios": completion.warm_ratios(launches),
    }


def outcomes(probe, root, revision, provider):
    """Validate the conflict control, stock provider and all six native schedules."""
    gate.verify_conflict(probe, root / "force-conflict", revision=revision)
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
        reports[name] = gate.summarize(probe, root / name, run, revision=revision)

    conflict = read_json(root / "force-conflict/inputs.json")
    if conflict["binaries"]["Npgsql.dll"] != provider or conflict.get("environment"):
        raise ValueError("Changed conflict control")
    return reports, builds[False]


def replay(probe, study=PROCESS):
    """Rebuild diagnostics and outcomes, tying each loaded library to an outcome build."""
    root = probe / study.folder
    control = read_json(probe / study.control / "inputs.json")
    provider = control["binaries"]["Npgsql.dll"]
    diagnostics = {}
    for label, revision in study.revisions.items():
        diagnostics[label] = profile(
            probe,
            root / label,
            revision,
            provider,
            detail=study.detail,
        )
        for kind in study.counters(label):
            name = f"{label}-{kind.name}"
            diagnostics[name] = placement.cost_summary(
                root / name, probe, revision, kind
            )
    check_evidence(diagnostics, study)
    for name, report in diagnostics.items():
        if report != read_json(root / name / "summary.json"):
            raise ValueError(f"Stale diagnostic report {name}")

    reports, candidate = outcomes(probe, root, study.pair.candidate, provider)
    if study.integrated:
        final, _ = outcomes(probe, root / "integrated", study.integrated, provider)
        reports.update({f"integrated/{name}": report for name, report in final.items()})
    originals = {"baseline": control["binaries"], "candidate": candidate}
    inputs = reduction.paired_inputs(probe, originals, study.pair)
    driver = read_json(root / WAVES[0] / "inputs.json")["binaries"]["matrix.dll"]
    if control["sdk"] != study.pair.baseline or not re.fullmatch(
        "[0-9a-f]{64}", driver
    ):
        raise ValueError("Unexpected warm control or worker")
    inputs["binaries"] = {**control["binaries"], "matrix.dll": driver}
    for name in study.waves:
        reports[name] = completion.warm_report(
            probe,
            root / name,
            inputs,
            inputs["libraries"],
            study.pair,
            study.design(name),
        )
    for name, inline in study.controls:
        reports[name] = replica_report(probe, root / name, inputs, study.pair, inline)
    reduction.verify_trials(root, reports)
    if combined(reports, study.waves) != read_json(root / "combined.json"):
        raise ValueError("Stale warm comparison")
    return reports


def collect(probe, sdk, work, study=PROCESS):
    """Build pinned SDKs in a fresh tree and keep instrumented clients outside timing."""
    work.mkdir()
    provider = read_json(probe / study.control / "inputs.json")["binaries"][
        "Npgsql.dll"
    ]
    diagnostics = {}
    for label, revision in study.revisions.items():
        target = work / label
        target.mkdir()
        folder = placement.collect_profiles(
            probe, sdk, target, revision, patches=traffic_patches(probe)
        )
        dump(
            folder / "summary.json",
            profile(
                probe,
                folder,
                revision,
                provider,
                detail=study.detail,
            ),
        )
        for kind in study.counters(label):
            name = f"{label}-{kind.name}"
            target = work / name
            target.mkdir()
            folder = placement.collect_costs(probe, sdk, target, revision, kind)
            diagnostics[name] = placement.cost_summary(folder, probe, revision, kind)
            dump(folder / "summary.json", diagnostics[name])
    check_evidence(diagnostics, study)
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, study.pair.baseline, baseline / "sdk")
    build(probe / "matrix", baseline, patch=gate.patches(probe, gate.RUNS[0]))
    gate.collect_timing(probe, sdk, work, study.pair.candidate)
    completion.collect_inline(probe, work, study.pair.candidate)
    clients, manifest = collect_warm(probe, sdk, work, baseline, study)
    dump(
        work / "combined.json",
        combined(
            {
                name: read_json(work / name / "results/summary.json")
                for name in study.waves
            },
            study.waves,
        ),
    )

    if study.integrated:
        integrated = work / "integrated"
        integrated.mkdir()
        gate.collect_timing(probe, sdk, integrated, study.integrated)
        completion.collect_inline(probe, integrated, study.integrated)
    collect_replicas(probe, work, clients, manifest, study)


def main():
    """Replay saved evidence by default or collect pinned SDKs in a new scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--study", choices=STUDIES, default=PROCESS.folder)
    args = parser.parse_args()
    study = STUDIES[args.study]
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe, study)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} timed allocation study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve(), study)
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
