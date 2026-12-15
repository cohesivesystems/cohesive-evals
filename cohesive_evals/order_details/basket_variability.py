"""Measure basket p99 with the same binaries in both positions and identical-reader controls."""

from math import sqrt
from shutil import copy2, copytree
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import basket, basket_tail, matrix
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.load import build_output, percentile

PREVIOUS, CANDIDATE = basket_tail.COMPARISONS["async"]
DUPLICATED, SINGLE = basket_tail.ADAPTER_ARMS


def launches():
    """Use each preparation order twice and alternate the first layout across pairs."""
    for index, pair in enumerate(basket.PROCESSES):
        order = (PREVIOUS, CANDIDATE) if index % 2 == 0 else (CANDIDATE, PREVIOUS)
        for duplicate in order:
            yield f"{pair}-duplicate-{duplicate}", index, duplicate


def reference(baseline):
    """Pin the already published crossover harness and both distinct adapter assemblies."""
    folder = baseline / CANDIDATE / "tail/adapters"
    inputs = read_json(folder / "inputs.json")
    adapters = {
        revision: read_json(baseline / revision / "shared/inputs.json")["binaries"][
            ADAPTER
        ]
        for revision in (PREVIOUS, CANDIDATE)
    }
    if adapters[PREVIOUS] == adapters[CANDIDATE]:
        raise ValueError("Expected two distinct basket adapters")
    return inputs, adapters


def collect(source, original, work, baseline):
    """Reuse the pinned client and exchange only the two isolated adapter DLLs between layouts."""
    inputs, adapters = reference(baseline)
    client = build_output(original / source.name)
    sources = matrix.sources(source, basket_tail.adapter_patches(source))
    if matrix.binaries(client) != inputs["binaries"] or inputs["sources"] != sources:
        raise ValueError("Changed basket crossover client")
    paths = {}
    for arm, revision in ((DUPLICATED, PREVIOUS), (SINGLE, CANDIDATE)):
        path = client.parent / arm / ADAPTER
        if sha(path) != adapters[revision]:
            raise ValueError("Changed crossover adapter")
        paths[revision] = path

    # The conventional arm stays in the default load context in both layouts.
    swapped = work / "swapped"
    copytree(client.parent, swapped)
    copy2(paths[PREVIOUS], swapped / SINGLE / ADAPTER)
    copy2(paths[CANDIDATE], swapped / DUPLICATED / ADAPTER)
    clients = {PREVIOUS: client, CANDIDATE: swapped / client.name}
    result = work / "results"
    result.mkdir()
    trials = {}
    for name, index, duplicate in launches():
        print("Basket crossover", name, flush=True)
        target = result / f"{name}.json.gz"
        matrix.capture_trial(clients[duplicate], work / name, target, index, "basket")
        trials[target.name] = sha(target)
        dump(
            result / "inputs.json", {**inputs, "trials": trials, "order": list(trials)}
        )
    return result


def contrast(ticks, duplicate, statistic):
    """Compare one quantile in the new/old direction and measure unsigned same-DLL variation."""
    first = statistic(ticks[DUPLICATED])
    clone = statistic(ticks["clone"])
    single = statistic(ticks[SINGLE])
    # Geometric means weight equal and opposite multiplicative effects equally.
    ratio = single / sqrt(first * clone)
    return (
        ratio if duplicate == PREVIOUS else 1 / ratio,
        max(first, clone) / min(first, clone),
    )


def process_metrics(data, trial, definition, duplicate):
    """Compute three p99 estimates from identical requests, preserving each schedule separately."""
    groups = {mode: [] for mode in basket.SCHEDULES}
    for mode, ticks, records in basket.checked_timings(
        data, trial, definition, sdk=basket_tail.ADAPTERS
    ):
        groups[mode].append((ticks, records))
    result = {}
    for mode, blocks in groups.items():
        pooled = {
            arm: [tick for ticks, _ in blocks for tick in ticks[arm]]
            for arm in basket_tail.ADAPTERS
        }
        windows = {
            "batchP99": [
                contrast(record["ticks"], duplicate, percentile)
                for _, records in blocks
                for record in records
            ],
            "blockP99": [contrast(ticks, duplicate, percentile) for ticks, _ in blocks],
            "processP99": [contrast(pooled, duplicate, percentile)],
            "processP50": [contrast(pooled, duplicate, median)],
        }
        result[mode] = {}
        for key, values in windows.items():
            effects, spreads = zip(*values, strict=True)
            result[mode][key] = {
                "newVsOld": median(effects),
                "duplicateSpread": median(spreads),
            }
    return result


def pair_summary(processes):
    """Cancel position effects within each reversed pair before summarizing independent launches."""
    result = {}
    for mode in basket.SCHEDULES:
        groups = {}
        for name, index, duplicate in launches():
            pair = basket.PROCESSES[index]
            for key, values in processes[name][mode].items():
                groups.setdefault(key, {}).setdefault(pair, {})[duplicate] = values
        result[mode] = {}
        for key, pairs in groups.items():
            ratios = {
                pair: sqrt(arms[PREVIOUS]["newVsOld"] * arms[CANDIDATE]["newVsOld"])
                for pair, arms in pairs.items()
            }
            result[mode][key] = {
                "pairedRatio": median(ratios.values()),
                "candidateLower": sum(r < 1 for r in ratios.values()),
                "byPair": ratios,
                "byDuplicatedBuild": {
                    revision: median(
                        arms[revision]["newVsOld"] for arms in pairs.values()
                    )
                    for revision in (PREVIOUS, CANDIDATE)
                },
                "duplicateSpread": median(
                    values["duplicateSpread"]
                    for arms in pairs.values()
                    for values in arms.values()
                ),
            }
    return result


def check_placement(data, duplicate, adapters):
    """Verify both independent loads of the duplicated version and the single opposing load."""
    other = CANDIDATE if duplicate == PREVIOUS else PREVIOUS
    if data["adapters"] != {
        DUPLICATED: adapters[duplicate],
        "clone": adapters[duplicate],
        SINGLE: adapters[other],
    }:
        raise ValueError("Changed basket adapter placement")


def summarize(folder, source, baseline):
    """Reject changed builds, duplicate trials, incorrect placement or runtime drift on replay."""
    inputs, adapters = reference(baseline)
    current = read_json(folder / "inputs.json")
    names = [name for name, _, _ in launches()]
    digests = set(current["trials"].values())
    if (
        current
        != {
            **inputs,
            "trials": current["trials"],
            "order": [f"{name}.json.gz" for name in names],
        }
        or len(digests) != len(names)
        or not digests.isdisjoint(inputs["trials"].values())
    ):
        raise ValueError("Changed or repeated crossover inputs")
    trials = matrix.verified_trials(
        folder, source, basket_tail.adapter_patches(source), names
    )
    root = baseline / CANDIDATE / "concise"
    definition = read_json(root / "definitions.json")["basket"]
    runtime = read_json(root / "summary.json")["runtime"]
    processes = {}
    for name, index, duplicate in launches():
        data = trials[name]
        check_placement(data, duplicate, adapters)
        if runtime != {"postgres": data["postgresImage"], "dotnet": data["runtimes"]}:
            raise ValueError(f"Changed runtime in {name}")
        processes[name] = process_metrics(data, index, definition, duplicate)
    return {
        "revisions": {
            r: read_json(baseline / r / "shared/inputs.json")["sdk"] for r in adapters
        },
        "calls": len(trials)
        * matrix.ROUNDS
        * basket.calls_per_schedule_block((*basket_tail.ADAPTERS, "csharp")),
        "perProcess": processes,
        **pair_summary(processes),
    }
