"""Profile native write allocation sites separately from synchronous state mapping."""

import json
import re

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build
from cohesive_evals.order_details.placement import runner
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


def measure_mapping(source, sdk, work, revision):
    """Build the independent synchronous control at the same commit and record its pins."""
    patch = source.parent / "writes/mapping.patch"
    export_sdk(sdk, revision, work / "sdk")
    client = build(source, work, patch=patch)
    with runner("direct", []) as linux:
        folder = linux.install(client, "mapping")
        result = json.loads(
            capture("docker", "exec", linux.name, "dotnet", f"{folder}/{client.name}")
        )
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
