"""Profile native write allocation sites separately from synchronous state mapping."""

import json
import re
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, build_output
from cohesive_evals.order_details.placement import runner
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import capture

OPERATIONS = ("update", "transaction", "insert", "optimistic")
STAGES = (
    "projectOnly",
    "fieldsToState",
    "typedToState",
    "validateSnapshot",
    "validateObservation",
)


def collect(source, sdk, work, baseline):
    """Trace each writer in its own database, then isolate mapping without database I/O."""
    labels = [f"{name}-{arm}" for name in OPERATIONS for arm in matrix.READERS]
    matrix.allocation_profiles(source, sdk, work, baseline, "writes", labels)
    measure_mapping(source, sdk, work, read_json(baseline / "inputs.json")["sdk"])
    return work


def build_control(source, original, work, baseline, patches):
    """Build an isolated client against the pinned matrix dependencies or fail on drift."""
    matrix.replay(baseline, source)
    inputs = read_json(baseline / "inputs.json")
    client = build_output(original / source.name)
    if matrix.binaries(client) != inputs["binaries"]:
        raise ValueError("Changed original write matrix")
    # Keep even the SDK and provider assembly hashes fixed across the control.
    shared = work / "shared" / client.name
    shutil.copytree(
        client.parent, shared.parent, ignore=shutil.ignore_patterns(client.name)
    )
    shutil.copy2(build(source, work, patch=patches), shared)
    return shared, inputs["sdk"]


WRITER_CONTROLS = {
    "write-reuse": (),
    "write-result": ("result.patch",),
    "write-typed": ("typed.patch",),
    "write-typed-result": ("result.patch", "typed.patch"),
}


def writer_patches(source, study):
    """Resolve a conventional writer variant from its ordered source changes."""
    folder = source.parent / "writes/result"
    return (
        *matrix.reuse_patches(source),
        *(folder / name for name in WRITER_CONTROLS[study]),
    )


def collect_reuse(source, original, work, baseline, *, study="write-reuse"):
    """Run one writer control with the original matrix dependencies, rejecting binary drift."""
    patches = writer_patches(source, study)
    shared, revision = build_control(source, original, work, baseline, patches)
    return matrix.capture_trials(source, shared, work, revision, patches, TRIALS)


def check_dependencies(source, original, current):
    """Reject a changed SDK, dependency or unchanged matrix executable."""
    client = source.name + ".dll"
    changed = {
        name
        for name in original["binaries"].keys() | current["binaries"].keys()
        if original["binaries"].get(name) != current["binaries"].get(name)
    }
    if (
        current["sdk"] != original["sdk"]
        or changed != {client}
        or not re.fullmatch("[0-9a-f]{64}", current["binaries"].get(client, ""))
    ):
        raise ValueError("Expected only the write matrix client to change")


def reuse_summary(folder, source, baseline, *, study="write-reuse"):
    """Require a fresh patched client with the same SDK, provider and runtime."""
    reference = matrix.replay(baseline, source)
    original = read_json(baseline / "inputs.json")
    current = read_json(folder / "inputs.json")
    check_dependencies(source, original, current)
    if set(original["trials"].values()) & set(current["trials"].values()):
        raise ValueError("Reused a write matrix trial")
    patches = writer_patches(source, study)
    result = matrix.summarize(folder, source, patches=patches)
    if any(reference[key] != result[key] for key in ("runtime", "strategies")):
        raise ValueError("Changed write matrix runtime or query strategies")
    return result


def run_mapping(client):
    """Run synchronous allocation loops in a separate Linux process without a database."""
    with runner("direct", []) as linux:
        folder = linux.install(client, "mapping")
        result = json.loads(
            capture("docker", "exec", linux.name, "dotnet", f"{folder}/{client.name}")
        )
    return result


STATE_STAGES = (
    *STAGES,
    "map",
    "mapAndValidate",
    "wrapperOnly",
    "requestOnly",
    "enumerateFields",
)


def state_patches(source):
    """Layer mapper instrumentation over the matched writer and original mapping loops."""
    root = source.parent / "writes"
    return (
        *matrix.reuse_patches(source),
        root / "mapping.patch",
        root / "state/state.patch",
    )


def collect_state(source, original, work, baseline):
    """Measure typed repository mapping separately from I/O using the matrix assemblies."""
    patches = state_patches(source)
    client, revision = build_control(source, original, work, baseline, patches)
    dump(
        work / "mapping.json",
        {
            **run_mapping(client),
            "sdk": revision,
            "sources": matrix.sources(source, patches),
            "binaries": matrix.binaries(client),
        },
    )
    return work


def state_summary(folder, source, baseline):
    """Validate the mapper control and convert thread allocation counters to bytes per call."""
    matrix.replay(baseline, source)
    record = read_json(folder / "mapping.json")
    check_dependencies(source, read_json(baseline / "inputs.json"), record)
    if (
        record["sources"] != matrix.sources(source, state_patches(source))
        or record["repetitions"] != matrix.PROFILE_CALLS
        or any(type(record[key]) is not int or record[key] < 0 for key in STATE_STAGES)
    ):
        raise ValueError("Invalid typed write control")
    return {key: record[key] / record["repetitions"] for key in STATE_STAGES}


def measure_mapping(source, sdk, work, revision):
    """Build the independent synchronous control at the same commit and record its pins."""
    patch = source.parent / "writes/mapping.patch"
    export_sdk(sdk, revision, work / "sdk")
    client = build(source, work, patch=patch)
    result = run_mapping(client)
    dump(
        work / "mapping.json",
        {
            **result,
            "sdk": revision,
            "client": sha(client),
            "patch": sha(patch),
            "transitions": sha(client.parent / "Cohesive.Transitions.dll"),
        },
    )


def mapping_costs(record, source, revision):
    """Reject stale mapping controls and return independent bytes per invocation."""
    if (
        record["sdk"] != revision
        or record["patch"] != sha(source.parent / "writes/mapping.patch")
        or record["repetitions"] != matrix.PROFILE_CALLS
        or any(
            not re.fullmatch("[0-9a-f]{64}", record[key])
            for key in ("client", "transitions")
        )
        or any(type(record[key]) is not int or record[key] < 0 for key in STAGES)
    ):
        raise ValueError("Invalid write mapping control")
    return {key: record[key] / record["repetitions"] for key in STAGES}


def checked_writes(folder, source, reference, revision):
    """Yield one validated record per operation and writer from the same build."""
    binaries = None
    for name in OPERATIONS:
        for arm in matrix.READERS:
            record = read_json(folder / f"{name}-{arm}.json")
            if (record["name"], record["writer"]) != (name, arm):
                raise ValueError("Wrong write operation or writer")
            total = matrix.validate_capture(
                record, source, reference, revision, "writes"
            )
            current = (record["client"], record["adapter"])
            if binaries is not None and current != binaries:
                raise ValueError("Mixed write profile binaries")
            binaries = current
            yield name, arm, record, total


def summarize(folder, source, baseline):
    """Verify all eight traces against a matrix and report sample weights apart from counters."""
    reference = matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    mapping = mapping_costs(read_json(folder / "mapping.json"), source, revision)
    operations = {name: {} for name in OPERATIONS}
    for name, arm, record, total in checked_writes(folder, source, reference, revision):
        # Site names include argument types. Classify by the declaring method only.
        weights = {}
        for site in record["sites"]:
            method = site["site"].partition("(")[0]
            if method.startswith(("Cohesive.Model.", "Cohesive.Transitions.Model.")):
                weights[method] = weights.get(method, 0) + site["weight"]
        operations[name][arm] = {
            "bytesPerCall": record["allocated"] / record["count"],
            "coverage": total / record["allocated"],
            "sampledModelBytesPerCall": sum(weights.values()) / record["count"],
            "sampledSites": {
                key: value / record["count"] for key, value in sorted(weights.items())
            },
        }
    return {"sdk": revision, "mappingBytes": mapping, "operations": operations}


def execution_patches(source):
    """Apply the same profiler to the command-reusing conventional writer."""
    return (*matrix.reuse_patches(source), source.parent / "writes/profile.patch")


def collect_execution(source, original, work, baseline):
    """Trace each matched writer with the exact dependencies of the explicit matrix."""
    patches = execution_patches(source)
    client, revision = build_control(source, original, work, baseline, patches)
    analyzer = build(source.parent / "cpu/Stacks", work)
    binaries = matrix.binaries(client)
    dump(
        work / "inputs.json",
        {
            "sdk": revision,
            "sources": matrix.sources(source, patches),
            "binaries": binaries,
        },
    )
    for name in OPERATIONS:
        for arm in matrix.READERS:
            label = f"{name}-{arm}"
            record = matrix.capture_allocations(work, client, analyzer, label)
            dump(
                work / f"{label}.json",
                {
                    **record,
                    "sdk": revision,
                    "patch": sha(patches[-1]),
                    "client": binaries[client.name],
                    "adapter": binaries["Cohesive.Adapters.Postgres.dll"],
                },
            )
    return work


def execution_summary(folder, source, baseline):
    """Check the matched build and separate sampled inner continuations from exact totals."""
    reference = matrix.replay(baseline, source)
    inputs = read_json(folder / "inputs.json")
    check_dependencies(source, read_json(baseline / "inputs.json"), inputs)
    if inputs["sources"] != matrix.sources(source, execution_patches(source)):
        raise ValueError("Changed write execution sources")
    binaries = inputs["binaries"]
    operations = {name: {} for name in OPERATIONS}
    for name, arm, record, total in checked_writes(
        folder, source, reference, inputs["sdk"]
    ):
        if (
            record["client"] != binaries[source.name + ".dll"]
            or record["adapter"] != binaries["Cohesive.Adapters.Postgres.dll"]
        ):
            raise ValueError("Unpinned write execution binaries")
        # The current frame can be a provider continuation. Use the allocated
        # state machine type, ignoring compiler-assigned method ordinals.
        mapped = [
            site
            for site in record["sites"]
            if "PostgresEntityRepository+<UpsertMapped>" in site["type"]
        ]
        operations[name][arm] = {
            "bytesPerCall": record["allocated"] / record["count"],
            "coverage": total / record["allocated"],
            "mappedSamples": sum(site["samples"] for site in mapped),
            "sampledMappedBytesPerCall": sum(site["weight"] for site in mapped)
            / record["count"],
        }
    return {"sdk": inputs["sdk"], "operations": operations}
