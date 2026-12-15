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


def reuse_patches(source):
    """Identify the conventional command-reuse control for collection and replay."""
    return (source.parent / "writes/commands/reuse.patch",)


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


def collect_reuse(source, original, work, baseline):
    """Patch only the conventional writer and run it with the original matrix dependencies."""
    patches = reuse_patches(source)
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


def reuse_summary(folder, source, baseline):
    """Require a fresh patched client with the same SDK, provider and runtime."""
    reference = matrix.replay(baseline, source)
    original = read_json(baseline / "inputs.json")
    current = read_json(folder / "inputs.json")
    check_dependencies(source, original, current)
    if set(original["trials"].values()) & set(current["trials"].values()):
        raise ValueError("Reused a write matrix trial")
    patches = reuse_patches(source)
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
    return (*reuse_patches(source), root / "mapping.patch", root / "state/state.patch")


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


def summarize(folder, source, baseline):
    """Verify all eight traces against a matrix and report sample weights apart from counters."""
    reference = matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    mapping = mapping_costs(read_json(folder / "mapping.json"), source, revision)
    binaries = set()
    operations = {}
    for name in OPERATIONS:
        writers = {}
        for arm in matrix.READERS:
            record = read_json(folder / f"{name}-{arm}.json")
            if (record["name"], record["writer"]) != (name, arm):
                raise ValueError("Wrong write operation or writer")
            total = matrix.validate_capture(
                record, source, reference, revision, "writes"
            )
            binaries.add((record["client"], record["adapter"]))
            # Site names include argument types. Classify by the declaring method only.
            weights = {}
            for site in record["sites"]:
                method = site["site"].partition("(")[0]
                if method.startswith(
                    ("Cohesive.Model.", "Cohesive.Transitions.Model.")
                ):
                    weights[method] = weights.get(method, 0) + site["weight"]
            writers[arm] = {
                "bytesPerCall": record["allocated"] / record["count"],
                "coverage": total / record["allocated"],
                "sampledModelBytesPerCall": sum(weights.values()) / record["count"],
                "sampledSites": {
                    key: value / record["count"]
                    for key, value in sorted(weights.items())
                },
            }
        operations[name] = writers
    if len(binaries) != 1:
        raise ValueError("Mixed write profile binaries")
    return {"sdk": revision, "mappingBytes": mapping, "operations": operations}
