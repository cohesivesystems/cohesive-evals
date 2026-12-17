"""Measure shared-stock allocation traffic and isolate individual SDK libraries under load."""

import argparse
import json
import re
import shutil
from collections import Counter
from enum import Enum, auto
from pathlib import Path
from statistics import median
from typing import NamedTuple

from cohesive_evals import order_batching as batches
from cohesive_evals import order_completion as completion
from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, checked_traffic, read_trials
from cohesive_evals.paired import compare
from cohesive_evals.runtime import capture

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
    PROCESS = auto()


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
    runtime_pairs: int = 0
    balanced_positions: tuple[str, ...] = ()

    def replica_design(self, name, inline):
        """Optionally give both revisions an even and an odd worker in each launch."""
        roles = duplicates(inline)
        if name in self.balanced_positions:
            # Startup position rotates. The original layout assigns both copies
            # of one build to the same parity within a single launch.
            return {k: roles[k] for k in ("old", "oldCopy", "new", "newCopy")}
        return roles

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
BALANCED_INLINE = ("positions", "positions-repeat", "positions-confirm")
CONVERSION = BINARY._replace(
    folder="json-conversion",
    runtime_pairs=12,
    balanced_positions=BALANCED_INLINE,
    controls=(*BINARY.controls, *((name, "1") for name in BALANCED_INLINE)),
    control="binary-capabilities/handoff",
    pair=BINARY.pair._replace(
        baseline=BINARY.pair.candidate,
        candidate="3ca6369907768e410b0302b540ff3a8397335561",
    ),
    costs=(*UPDATES.costs, placement.RUNTIME, placement.JSON_CONVERSION),
)
# Both copies of a revision should span odd and even startup positions
# in every fixed-socket launch, including the default socket control.
SPLIT_CONTROLS = (
    ("default", "0"),
    ("inline", "1"),
    ("default-repeat", "0"),
    ("inline-repeat", "1"),
    ("default-confirm", "0"),
    ("inline-confirm", "1"),
)
PORTABLE = CONVERSION._replace(
    folder="portable-values",
    control="json-conversion/handoff",
    pair=VALIDATION.pair._replace(
        baseline=CONVERSION.pair.candidate,
        candidate="d212d2f641064a238254ea27ed54b19af52426a6",
    ),
    costs=(*UPDATES.costs, placement.RUNTIME, placement.VALUES),
    controls=SPLIT_CONTROLS,
    balanced_positions=tuple(name for name, _ in SPLIT_CONTROLS),
)
SUBJECTS = PORTABLE._replace(
    folder="subjects",
    control="portable-values/handoff",
    pair=PROCESS.pair._replace(
        baseline=PORTABLE.pair.candidate,
        candidate="64a1fd6043588d7639af539313c4fc28f420a6b7",
    ),
    costs=(*PORTABLE.costs, placement.SUBJECTS),
)
STUDIES = {
    study.folder: study
    for study in (
        PROCESS,
        FIELDS,
        VALIDATION,
        PROPERTIES,
        UPDATES,
        BINARY,
        CONVERSION,
        PORTABLE,
        SUBJECTS,
    )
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


def replica_report(probe, folder, inputs, pair, design):
    """Hold socket scheduling fixed, verifying both copies of each library."""
    samples = completion.warm_samples(
        probe, folder, inputs, inputs["libraries"], pair, design
    )
    return {**samples, "effects": replica_effects(samples["launches"])}


def collect_replicas(probe, work, clients, manifest, study):
    """Repeat the worker experiment with the socket policy fixed for all roles."""
    for name, inline in study.controls:
        root = work / name
        root.mkdir()
        design = study.replica_design(name, inline)
        folder = completion.capture_workers(
            root,
            clients,
            manifest,
            manifest["libraries"],
            study.pair,
            design,
        )
        dump(
            folder / "summary.json",
            replica_report(probe, folder, manifest, study.pair, design),
        )


def runtime_schedule(count):
    """Reverse the two process launches on alternate pairs to balance startup order."""
    for i in range(count):
        yield ("candidate", "baseline") if i % 2 else ("baseline", "candidate")


def runtime_report(folder, study, inputs, control):
    """Check the isolated runtime driver and library swap, then compare paired medians."""
    record = read_json(folder / "pairs.json")
    expected = {
        arm: {
            **inputs["binaries"],
            "matrix.dll": control["client"],
            study.pair.library: digest,
        }
        for arm, digest in inputs["libraries"].items()
    }
    if record["binaries"] != expected:
        raise ValueError("Changed runtime worker dependencies")
    measurements = {"baseline": [], "candidate": []}
    for order, pair in zip(
        runtime_schedule(study.runtime_pairs), record["pairs"], strict=True
    ):
        for arm, row in zip(order, pair, strict=True):
            if (
                row["arm"] != arm
                or row["runtime"] != control["runtime"]
                or row["version"] != control["version"]
                or row["count"] != placement.RUNTIME.count
            ):
                raise ValueError("Unexpected runtime launch or environment")
            measurements[arm].append(placement.runtime_costs(row["results"]))
    report = {"sha256": sha(folder / "pairs.json")}
    for key in ("bytesPerOrder", "microsecondsPerOrder"):
        baseline = [row[key] for row in measurements["baseline"]]
        candidate = [row[key] for row in measurements["candidate"]]
        report[key] = {
            "baseline": median(baseline),
            "candidate": median(candidate),
            **compare(candidate, baseline),
        }
    return report


def collect_runtime_pairs(work, study, clients, inputs):
    """Run the same database-free driver against the two verified native worker builds."""
    root = work / "runtime-pairs"
    root.mkdir()
    folder = root / "results"
    folder.mkdir()
    driver = matrix.build_output(work / "before-runtime/matrix")
    control = read_json(work / "before-runtime/results/counters.json")
    programs = {}
    for arm, client in clients.items():
        target = root / arm
        shutil.copytree(client.parent, target)
        programs[arm] = target / driver.name
        shutil.copyfile(driver, programs[arm])
    binaries = {arm: matrix.binaries(client) for arm, client in programs.items()}
    pairs = []
    for order in runtime_schedule(study.runtime_pairs):
        pair = []
        for arm in order:
            row = json.loads(capture("dotnet", programs[arm]))
            if "failure" in row:
                raise matrix.WrongResult(row["failure"])
            pair.append({"arm": arm, **row})
        pairs.append(pair)
    dump(folder / "pairs.json", {"binaries": binaries, "pairs": pairs})
    dump(folder / "summary.json", runtime_report(folder, study, inputs, control))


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


def profile(probe, folder, revision, provider, *, detail=Detail.SUMMARY, patches=None):
    """Subtract the matched C# allocation samples by nearest frame namespace and by type."""
    sources = matrix.sources(probe / "matrix", patches or traffic_patches(probe))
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
            if detail == Detail.PROCESS and frame.startswith("Cohesive.Processes."):
                methods[frame.partition("(")[0], site["type"]] += weight
            if detail in (Detail.STATE, Detail.PROVIDER) and frame.startswith(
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

    if patches:
        result["binaries"] = records["sdk"]["binaries"]
        result["analyzer"] = records["sdk"]["analyzer"]
        result["analyzerSources"] = matrix.sources(
            probe.parent / "order-details-http/cpu/Stacks"
        )
    if detail == Detail.PROVIDER:
        # Subtract like-for-like sampled frames, never subtract a sampled provider
        # estimate from the exact end-to-end process counter.
        result["sampledExcessOutsideNpgsql"] = (
            sum(groups.values()) - groups["Npgsql"]
        ) / matrix.PROFILE_CALLS
        result["sampledWriterSites"] = {
            frame: size / matrix.PROFILE_CALLS for frame, size in writers.most_common()
        }
    if detail == Detail.PROCESS:
        result["processSites"] = [
            {"frame": frame, "type": kind, "bytes": weight / matrix.PROFILE_CALLS}
            for (frame, kind), weight in methods.most_common()
        ]
    if detail in (Detail.STATE, Detail.PROVIDER):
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
        reports[name] = replica_report(
            probe, root / name, inputs, study.pair, study.replica_design(name, inline)
        )
    if study.runtime_pairs:
        folder = root / "runtime-pairs"
        driver = read_json(root / "before-runtime/counters.json")
        if runtime_report(folder, study, inputs, driver) != read_json(
            folder / "summary.json"
        ):
            raise ValueError("Stale runtime comparison")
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
    if study.runtime_pairs:
        collect_runtime_pairs(work, study, clients, manifest)


ACTIVATION_PAIR = reduction.Comparison(
    batches.RESULT.revision,
    batches.ACTIVATION.revision,
    patches=("activation/primary-worker.patch",),
)


class BatchedAllocationStudy(NamedTuple):
    """Bind a stock placement study to an isolated library comparison and its meters."""

    stock: batches.Study
    pair: reduction.Comparison
    meters: dict[str, placement.CounterProbe]
    detail: Detail = Detail.SUMMARY
    warmup_revision: str | None = None
    extra_passes: tuple[str, ...] = ()


ACTIVATION = BatchedAllocationStudy(
    batches.ACTIVATION,
    ACTIVATION_PAIR,
    {"before": placement.ACTIVATION, "after": placement.ACTIVATION},
)
TRANSITION_TRACE = BatchedAllocationStudy(
    batches.TRANSITION_TRACE,
    VALIDATION.pair._replace(
        baseline=batches.ACTIVATION.revision,
        candidate=batches.TRANSITION_TRACE.revision,
        patches=(*VALIDATION.pair.patches, *ACTIVATION_PAIR.patches),
    ),
    placement.TRACE_METERS,
)


def prefix_study(stock, meter, warmup_revision=None, *, extra_passes=()):
    """Compare process libraries on one SQL policy, optionally isolating warmup order."""
    revisions = (batches.TRANSITION_TRACE.revision, stock.revision, warmup_revision)
    if len(set(revisions)) != len(revisions):
        raise ValueError("Prefix controls require distinct SDK revisions")
    return BatchedAllocationStudy(
        stock,
        ACTIVATION_PAIR._replace(
            baseline=batches.TRANSITION_TRACE.revision,
            candidate=stock.revision,
        ),
        {"before": meter, "after": meter},
        Detail.PROCESS,
        warmup_revision,
        extra_passes,
    )


FIRST_PREFIX = prefix_study(batches.FIRST_PREFIX, placement.FIRST_PREFIX)
PROCESS_PREFIX = prefix_study(
    batches.PROCESS_PREFIX,
    placement.PROCESS_PREFIX,
    batches.FIRST_PREFIX.revision,
    extra_passes=("third", "fourth"),
)
BATCHED = {
    s.stock.folder: s for s in (ACTIVATION, TRANSITION_TRACE, FIRST_PREFIX, PROCESS_PREFIX)
}


def activation_patches(probe):
    """Mark a single shared-SKU batch on the same primary-key policy as the timed run."""
    return (
        *batches.patches(probe, batches.ACTIVATION),
        probe / "activation/report.patch",
    )


def activation_diagnostics(probe, folders, label, revision, study):
    """Compare the marked traffic with the published stock provider and check the meter."""
    provider = read_json(probe / batches.RESULT.folder / "ordinary/inputs.json")[
        "binaries"
    ]["Npgsql.dll"]
    traffic = profile(
        probe,
        folders[label],
        revision,
        provider,
        patches=activation_patches(probe),
        detail=study.detail,
    )
    meter = placement.cost_summary(
        folders[f"{label}-meter"], probe, revision, study.meters[label]
    )
    return {label: traffic, f"{label}-meter": meter}


def replay_activation(probe, study=ACTIVATION):
    """Recompute profiles and verify that workers exchanged only the selected library."""
    root = probe / study.stock.folder
    reports = batches.replay(probe, study.stock)
    diagnostics = {}
    builds = {}
    for label, (role, revision) in zip(
        ("before", "after"), study.pair.revisions.items(), strict=True
    ):
        folders = {name: root / name for name in (label, f"{label}-meter")}
        diagnostics.update(
            activation_diagnostics(probe, folders, label, revision, study)
        )
        builds[role] = diagnostics[label]["binaries"]
    expected = diagnostics["before-meter"]
    if study.warmup_revision:
        diagnostics["first-meter"] = placement.cost_summary(
            root / "first-meter", probe, study.warmup_revision, study.meters["after"]
        )
    for name, record in diagnostics.items():
        if name.endswith("-meter") and any(
            record[key] != expected[key] for key in ("evidence", "runtime", "version")
        ):
            raise ValueError("Changed process evidence or diagnostic runtime")
    for name, actual in diagnostics.items():
        if actual != read_json(root / name / "summary.json"):
            raise ValueError(f"Stale {study.stock.folder} profile {name}")
    driver = None
    for name in ("paired", "repeat", *study.extra_passes):
        folder = root / name
        reports[name] = reduction.direct(probe, folder, builds, study=study.pair)
        current = read_json(folder / "inputs.json")["binaries"]["matrix.dll"]
        if driver is not None and current != driver:
            raise ValueError("Changed matched worker between passes")
        driver = current
    reduction.verify_reports(root, reports, extra_passes=study.extra_passes)
    return reports


def collect_activation(probe, sdk, work, study=ACTIVATION):
    """Collect marked profiles, stock timing schedules and matched crossover passes."""
    work.mkdir()
    profiles = []
    for label, revision in zip(
        ("before", "after"), study.pair.revisions.values(), strict=True
    ):
        target = work / label
        target.mkdir()
        profiles.append(target)
        folder = placement.collect_profiles(
            probe, sdk, target, revision, patches=activation_patches(probe)
        )
        meter = work / f"{label}-meter"
        meter.mkdir()
        counters = placement.collect_costs(
            probe, sdk, meter, revision, study.meters[label]
        )
        folders = {label: folder, f"{label}-meter": counters}
        for name, report in activation_diagnostics(
            probe, folders, label, revision, study
        ).items():
            dump(folders[name] / "summary.json", report)
    if study.warmup_revision:
        # Run the prototype with the new warmup, keeping the original control intact.
        target = work / "first-meter"
        target.mkdir()
        meter = study.meters["after"]
        folder = placement.collect_costs(probe, sdk, target, study.warmup_revision, meter)
        dump(
            folder / "summary.json",
            placement.cost_summary(folder, probe, study.warmup_revision, meter),
        )
    batches.collect(probe, sdk, work / "stock", study.stock)
    reduction.collect_pairs(
        probe,
        sdk,
        work / "paired",
        profiles,
        study=study.pair,
        extra_passes=study.extra_passes,
    )


def main():
    """Replay saved evidence by default or collect pinned SDKs in a new scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--study", choices=(*STUDIES, *BATCHED), default=PROCESS.folder)
    args = parser.parse_args()
    batched = BATCHED.get(args.study)
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = (
            replay_activation(probe, batched)
            if batched
            else replay(probe, STUDIES[args.study])
        )
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} timed allocation study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        if batched:
            collect_activation(probe, args.sdk.resolve(), args.work.resolve(), batched)
        else:
            collect(probe, args.sdk.resolve(), args.work.resolve(), STUDIES[args.study])
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
