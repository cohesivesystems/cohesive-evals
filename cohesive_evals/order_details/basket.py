"""Measure basket authoring in a shared process with two independently prepared controls."""

from itertools import permutations
from statistics import median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS, compare

SDK = ("explicit", "clone", "concise")
READERS = (*SDK, "csharp")
PROCESSES = (*TRIALS, "fourth", "fifth", "sixth")
SCHEDULES = ("batched", "interleaved")
ORDERS = tuple(permutations(READERS))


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


def checked_blocks(data, trial, definition):
    """Validate setup and all timed permutations before comparing the same calls per reader."""
    setup = tuple(permutations(SDK))[trial]
    if (
        data["trial"] != trial
        or tuple(data["assembly"]) != setup
        or data["strategies"] != {key: {**definition, "compiled": True} for key in SDK}
        or data["version"] != "17.10"
        or data["frequency"] != 1_000_000_000
        or data["warmups"] != 2
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or len(data["samples"]) != matrix.ROUNDS * len(ORDERS)
    ):
        raise ValueError("Changed basket reader or incomplete schedule")

    samples = iter(data["samples"])
    for block in range(matrix.ROUNDS):
        schedule = SCHEDULES[(block + trial) % 2]
        durations = {name: [] for name in READERS}
        for step in range(len(ORDERS)):
            sample = next(samples)
            order = ORDERS[(step + trial + block + data["warmups"]) % len(ORDERS)]
            if (
                sample["block"] != block
                or sample["schedule"] != schedule
                or tuple(sample["order"]) != order
                or set(sample["ticks"]) != set(READERS)
            ):
                raise ValueError("Unexpected basket order")
            for name, ticks in sample["ticks"].items():
                if len(ticks) != matrix.COUNT or any(
                    type(t) is not int or t <= 0 for t in ticks
                ):
                    raise ValueError("Invalid basket timing")
                durations[name].extend(ticks)
        yield (
            schedule,
            {name: median(values) / 1000 for name, values in durations.items()},
        )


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
    calls_per_block = len(ORDERS) * matrix.COUNT * len(READERS)
    return {
        "sdk": sdk,
        "calls": len(PROCESSES) * matrix.ROUNDS * calls_per_block,
        "perProcess": per_process,
        **{s: block_summary(blocks) for s, blocks in combined.items()},
    }
