"""Measure basket declarations and indexed lookups with balanced, same-process controls."""

from itertools import permutations
from math import factorial
from statistics import median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.fixture import plan_nodes
from cohesive_evals.paired import TRIALS, compare

SDK = ("explicit", "clone", "concise")
READERS = (*SDK, "csharp")
PROCESSES = (*TRIALS, "fourth", "fifth", "sixth")
SCHEDULES = ("batched", "interleaved")
COST_READERS = ("sdk", "schema", "raw", "csharp")


def patches(source):
    """Pin the isolated basket experiment without modifying SDK sources or the conventional reader."""
    return (source.parent / "authoring/basket/compare.patch",)


def collect(source, sdk, work, baseline):
    """Build one client on the control revision and vary only reader preparation and execution order."""
    matrix.replay(baseline, source)
    if "basket" not in read_json(baseline / "definitions.json"):
        raise ValueError("Missing explicit basket definition")
    revision = read_json(baseline / "inputs.json")["sdk"]
    return matrix.collect_trials(
        source, sdk, work, revision, patches(source), PROCESSES, "basket"
    )


def checked_blocks(data, trial, definition, *, statistic=median, sdk=SDK):
    """Validate setup and all timed permutations before comparing the same calls per reader."""
    for schedule, durations, _ in checked_timings(data, trial, definition, sdk=sdk):
        yield schedule, block_statistics(durations, statistic)


def checked_timings(data, trial, definition, *, sdk=SDK):
    """Verify the preparation order and compiled definition before exposing native timings."""
    strategies = {key: {**definition, "compiled": True} for key in sdk}
    yield from verified_schedule(data, trial, sdk, strategies)


def verified_schedule(data, trial, sdk, strategies, *, count=matrix.COUNT):
    """Require the expected reader identities and preparation order before decoding ticks."""
    setup = tuple(permutations(sdk))[trial]
    if tuple(data["assembly"]) != setup or data["strategies"] != strategies:
        raise ValueError("Changed basket reader")
    yield from timed_blocks(data, trial, (*sdk, "csharp"), count=count)


def measured_blocks(data, trial, readers, *, statistic=median):
    """Validate complete permutation coverage and compute a per-reader time statistic in microseconds."""
    for schedule, durations, _ in timed_blocks(data, trial, readers):
        yield schedule, block_statistics(durations, statistic)


def block_statistics(durations, statistic):
    """Reduce each arm's validated nanosecond samples to one statistic in microseconds."""
    return {name: statistic(values) / 1000 for name, values in durations.items()}


def timed_blocks(data, trial, readers, *, count=matrix.COUNT):
    """Yield validated timings and their matching permutation records in acquisition order."""
    orders = tuple(permutations(readers))
    if (
        data["trial"] != trial
        or data["version"] != "17.10"
        or data["frequency"] != 1_000_000_000
        or data["warmups"] != 2
        or data["count"] != count
        or data["rounds"] != matrix.ROUNDS
        or len(data["samples"]) != matrix.ROUNDS * len(orders)
    ):
        raise ValueError("Changed basket reader or incomplete schedule")

    samples = iter(data["samples"])
    for block in range(matrix.ROUNDS):
        schedule = SCHEDULES[(block + trial) % 2]
        records = []
        durations = {name: [] for name in readers}
        for step in range(len(orders)):
            sample = next(samples)
            records.append(sample)
            order = orders[(step + trial + block + data["warmups"]) % len(orders)]
            if (
                sample["block"] != block
                or sample["schedule"] != schedule
                or tuple(sample["order"]) != order
                or set(sample["ticks"]) != set(readers)
            ):
                raise ValueError("Unexpected basket order")
            for name, ticks in sample["ticks"].items():
                if len(ticks) != count or any(
                    type(t) is not int or t <= 0 for t in ticks
                ):
                    raise ValueError("Invalid basket timing")
                durations[name].extend(ticks)
        yield schedule, durations, records


def block_summary(blocks):
    """Compare block p50s directly and against the mean p50 of two explicit preparations."""
    values = {name: [b[name] for b in blocks] for name in READERS}
    controls = [(b["explicit"] + b["clone"]) / 2 for b in blocks]
    return {
        "medianUs": {name: median(samples) for name, samples in values.items()},
        "conciseVsControls": compare(values["concise"], controls),
        "conciseVsExplicit": compare(values["concise"], values["explicit"]),
        "conciseVsClone": compare(values["concise"], values["clone"]),
        "cloneVsExplicit": compare(values["clone"], values["explicit"]),
        "conciseVsCsharp": compare(values["concise"], values["csharp"]),
        "controlsVsCsharp": compare(controls, values["csharp"]),
    }


def summarize(folder, source, baseline):
    """Replay a crossover on the original matrix SDK and preserve independent process results."""
    reference = matrix.replay(baseline, source)
    sdk = read_json(baseline / "inputs.json")["sdk"]
    if read_json(folder / "inputs.json")["sdk"] != sdk:
        raise ValueError("Changed basket SDK")
    definition = read_json(baseline / "definitions.json")["basket"]
    trials = matrix.verified_trials(folder, source, patches(source), PROCESSES)
    first = trials[PROCESSES[0]]
    if reference["runtime"] != {
        "postgres": first["postgresImage"],
        "dotnet": first["runtimes"],
    }:
        raise ValueError("Changed basket runtime")
    per_process = {}
    combined = {s: [] for s in SCHEDULES}
    for trial, (name, data) in enumerate(trials.items()):
        groups = {s: [] for s in SCHEDULES}
        for schedule, block in checked_blocks(data, trial, definition):
            groups[schedule].append(block)
            combined[schedule].append(block)
        per_process[name] = {
            "preparation": data["assembly"],
            **{s: block_summary(blocks) for s, blocks in groups.items()},
        }
    calls_per_block = calls_per_schedule_block(READERS)
    return {
        "sdk": sdk,
        "calls": len(PROCESSES) * matrix.ROUNDS * calls_per_block,
        "perProcess": per_process,
        **{s: block_summary(blocks) for s, blocks in combined.items()},
    }


def calls_per_schedule_block(readers):
    """Count calls across every permutation in one timing block."""
    return factorial(len(readers)) * matrix.COUNT * len(readers)


def cost_patches(source):
    """Layer plan capture and two SQL controls over the existing basket schedule."""
    return (*patches(source), source.parent / "authoring/basket/cost.patch")


def collect_cost(source, sdk, work, baseline):
    """Select the SDK from a verified explicit matrix and collect one crossover per trial."""
    matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    return matrix.collect_trials(
        source, sdk, work, revision, cost_patches(source), TRIALS, "basket"
    )


def lookup_plan(data, name, definition, *, direct=False):
    """Check the timed command against its artifact and report the executed order lookup."""
    evidence = data["strategies"][name]
    command = data["commands"][name]
    (plan,) = data["plans"][name]
    root = plan["Plan"]
    sql = evidence["sql"]
    if direct and name == "sdk":
        # Only the standalone query proves ordinal equality of the input.
        # Hold the other columns, filters, and presence marker byte-for-byte.
        first = '"orders"."id" AS "slot_0", '
        if not sql.startswith("SELECT " + first):
            raise ValueError("Unexpected leading basket key")
        sql = sql.replace(first, "", 1)
    bounded = (
        command == f"{sql} LIMIT 65"
        if direct
        else command.endswith(f"FROM ({sql}) AS bounded_result LIMIT 65")
    )
    if (
        evidence["query"] != definition["query"]
        or evidence["compiled"] is not True
        or not bounded
        or root["Node Type"] != "Limit"
        or root["Actual Rows"] != 8
    ):
        raise ValueError("Unexpected basket query or bounds")
    scans = [node for node in plan_nodes(root) if node.get("Relation Name") == "orders"]
    if len(scans) != 1 or scans[0]["Actual Rows"] != 1 or scans[0]["Actual Loops"] != 1:
        raise ValueError("Expected one order lookup")
    scan = scans[0]
    return {
        "scan": scan["Node Type"],
        "index": scan.get("Index Name"),
        "condition": scan.get("Index Cond"),
        "discarded": scan.get("Rows Removed by Filter", 0),
    }


def lookup_trials(folder, source, baseline, patches, *, direct=False):
    """Verify the pinned SDK, prepared statements and plans before analyzing basket timings."""
    reference = matrix.replay(baseline, source)
    sdk = read_json(baseline / "inputs.json")["sdk"]
    if read_json(folder / "inputs.json")["sdk"] != sdk:
        raise ValueError("Changed lookup SDK")
    definition = read_json(baseline / "definitions.json")["basket"]
    trials = matrix.verified_trials(folder, source, patches, TRIALS)
    plans = {}
    for name, data in trials.items():
        if reference["runtime"] != {
            "postgres": data["postgresImage"],
            "dotnet": data["runtimes"],
        } or data["strategies"]["sdk"] != {**definition, "compiled": True}:
            raise ValueError("Changed lookup runtime or artifact")
        plans[name] = {
            arm: lookup_plan(data, arm, definition, direct=direct)
            for arm in ("sdk", "schema")
        }
    return sdk, plans, trials


def cost_summary(folder, source, baseline):
    """Replay the four arms on the matrix runtime and compare medians within balanced blocks."""
    sdk, plans, trials = lookup_trials(folder, source, baseline, cost_patches(source))
    groups = {s: [] for s in SCHEDULES}
    for trial, data in enumerate(trials.values()):
        for schedule, block in measured_blocks(data, trial, COST_READERS):
            groups[schedule].append(block)
    result = {
        "sdk": sdk,
        "calls": len(TRIALS) * matrix.ROUNDS * calls_per_schedule_block(COST_READERS),
        "plans": plans,
    }
    for schedule, blocks in groups.items():
        values = {key: [block[key] for block in blocks] for key in COST_READERS}
        result[schedule] = {
            "medianUs": {key: median(samples) for key, samples in values.items()},
            "vsCsharp": {
                key: compare(values[key], values["csharp"])
                for key in ("sdk", "schema", "raw")
            },
            "sdkVsRaw": compare(values["sdk"], values["raw"]),
            "schemaVsSdk": compare(values["schema"], values["sdk"]),
        }
    return result


ALLOCATION = "authoring/basket/allocation"


def collect_allocations(source, sdk, work, baseline):
    """Capture independent EventPipe profiles of both basket readers from one matrix SDK."""
    matrix.allocation_profiles(source, sdk, work, baseline, ALLOCATION, matrix.READERS)
    return work


def repeat_allocations(source, original, work, baseline):
    """Re-run both marked readers on the saved build alongside the matching matrix."""
    allocation_summary(original, source, baseline / "explicit")
    return matrix.repeat_profiles(source, original, work)


def repeated_allocation_summary(folder, source, baseline):
    """Check provenance against the original trace and require fresh allocation samples."""
    original = baseline / "after"
    allocation_summary(original, source, baseline / "explicit")
    for label in matrix.READERS:
        prior = read_json(original / f"{label}.json")
        current = read_json(folder / f"{label}.json")
        if (
            any(prior.get(key) != current.get(key) for key in matrix.CAPTURE_PINS)
            or "settings" in current
            or current["sites"] == prior["sites"]
        ):
            raise ValueError("Changed basket build or reused allocation samples")
    return allocation_summary(folder, source, baseline / "explicit")


def allocation_summary(folder, source, baseline):
    """Validate matched processes and separate sampled type estimates from process totals."""
    reference = matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    result = {}
    builds = set()
    for label in matrix.READERS:
        record = read_json(folder / f"{label}.json")
        if record["reader"] != label:
            raise ValueError("Unexpected basket allocation reader")
        total = matrix.validate_capture(record, source, reference, revision, ALLOCATION)
        builds.add((record["client"], record["adapter"]))
        # A tick represents traffic since the preceding sample. Preserve the full
        # type distribution rather than attributing a fixed size to one object.
        weights = {}
        for site in record["sites"]:
            kind = site["type"]
            weights[kind] = weights.get(kind, 0) + site["weight"]
        result[label] = {
            "bytesPerRead": record["allocated"] / record["count"],
            "coverage": total / record["allocated"],
            "sampledBytesPerRead": {
                kind: weight / record["count"]
                for kind, weight in sorted(weights.items(), key=lambda pair: -pair[1])
            },
        }
    if len(builds) != 1:
        raise ValueError("Different basket allocation builds")
    return result
