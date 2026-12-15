"""Compare update tails under shared PostgreSQL load with an independently loaded duplicate."""

from itertools import batched
from math import sqrt
from statistics import median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import (
    basket,
    basket_tail,
    matrix,
)
from cohesive_evals.order_details import (
    basket_variability as crossover,
)
from cohesive_evals.order_details.load import percentile

REVISIONS = ("baseline", "candidate")
ARMS = ("primary", "clone", "single")


def inputs(source, baseline):
    """Pin both full SDK distributions, requiring the original matrix and identical driver."""
    builds = {}
    for revision in REVISIONS:
        root = baseline / revision / "concise"
        matrix.replay(
            root, source, patches=matrix.authoring_patches(source, "authoring")
        )
        builds[revision] = read_json(root / "inputs.json")
    current = builds["candidate"]
    names = tuple(
        sorted(name for name in current["binaries"] if name.startswith("Cohesive"))
    )
    provider = crossover.Provider(names)
    adapters = {
        key: provider.identity(value["binaries"]) for key, value in builds.items()
    }
    if len(set(adapters.values())) != 2 or builds["baseline"]["sdk"] == current["sdk"]:
        raise ValueError("Expected distinct update builds")
    shared = set(current["binaries"]) - set(names) - {"matrix.dll"}
    if any(
        builds["baseline"]["binaries"][name] != current["binaries"][name]
        for name in shared
    ):
        raise ValueError("Changed shared driver")
    patches = (
        *matrix.authoring_patches(source, "authoring"),
        source.parent / "writes/tail/update.patch",
    )
    return builds, provider, adapters, patches


def collect(source, original, work, baseline):
    """Build one shared client and rotate the two isolated SDKs through reversed pairs."""
    builds, provider, adapters, patches = inputs(source, baseline)
    arms = (ARMS[0], ARMS[2])
    client = basket_tail.build_adapters(
        source,
        original,
        work,
        baseline,
        REVISIONS,
        patches,
        provider.assemblies,
        variant="concise",
        arms=arms,
    )
    manifest = {
        **builds["candidate"],
        "sources": matrix.sources(source, patches),
        "binaries": matrix.binaries(client),
    }
    return crossover.run_layouts(
        client, work, manifest, adapters, provider, arms=arms, operation="update"
    )


def reverse(source, original, work, baseline):
    """Use the exact swapped client from the first comparison to reverse each pair."""
    _, provider, adapters, _ = inputs(source, baseline)
    client = original / "swapped/matrix.dll"
    manifest = read_json(original / "results/inputs.json")
    if matrix.binaries(client) != manifest["binaries"]:
        raise ValueError("Changed reverse update client")
    return crossover.run_layouts(
        client,
        work,
        manifest,
        {key: adapters[key] for key in reversed(REVISIONS)},
        provider,
        arms=(ARMS[0], ARMS[2]),
        operation="update",
    )


def coincidence(records, threshold):
    """Count SDK tails beside slow C# updates and after a circular half-window shift."""
    slow = aligned = shifted = 0
    for row in records:
        control = row["ticks"]["csharp"]
        # Each index represents a cycle of four consecutive calls in the same order.
        # Shift within this same permutation to retain its overall traffic level.
        offset = len(control) // 2
        for arm in ARMS:
            for i, tick in enumerate(row["ticks"][arm]):
                if tick >= threshold:
                    slow += 1
                    aligned += control[i] >= threshold
                    shifted += control[(i + offset) % len(control)] >= threshold
    return {
        "thresholdNs": threshold,
        "sdkCalls": slow,
        "sameCycle": aligned,
        "shifted": shifted,
    }


def duplicate_windows(records, size):
    """Compare identical SDKs with the same C# denominator at the original matrix scale."""
    spreads = []
    for group in batched(records, size, strict=True):
        ratios = []
        for arm in ARMS[:2]:
            ratios.append(
                median(
                    percentile(row["ticks"][arm]) / percentile(row["ticks"]["csharp"])
                    for row in group
                )
            )
        spreads.append(max(ratios) / min(ratios))
    return spreads


def counters(data, duplicate, result):
    """Check pause and byte counters, then compare complete windows without a GC pause."""
    summary = {}
    names = (*ARMS, "csharp")
    for mode in basket.SCHEDULES:
        records = [row for row in data["samples"] if row["schedule"] == mode]
        labels = set(names) if mode == "batched" else {"all"}
        clean = {key: [] for key in names}
        slow = {key: 0 for key in names}
        for row in records:
            for field, minimum in (("allocated", 1), ("pauses", 0)):
                values = row[field]
                if set(values) != labels or any(
                    type(v) is not int or v < minimum for v in values.values()
                ):
                    raise ValueError(f"Invalid {mode} write {field}")
            # Exclude the entire four-writer permutation for the sensitivity
            # check. Never selectively drop one writer's outliers.
            if not any(row["pauses"].values()):
                for key in names:
                    clean[key].extend(row["ticks"][key])
            for key in names:
                slow[key] += sum(t >= 1_000_000 for t in row["ticks"][key])

        if not clean["csharp"]:
            raise ValueError("No complete pause-free permutation")
        effect, spread = crossover.contrast(
            clean, duplicate, percentile, REVISIONS[0], arms=ARMS
        )
        result[mode]["pauseFreeP99"] = {"newVsOld": effect, "duplicateSpread": spread}
        summary[mode] = {
            "windows": len(records),
            "pauseFreeWindows": len(clean["csharp"]) // data["count"],
            "atLeastOneMs": slow,
            "p99Us": {
                arm: percentile([t for row in records for t in row["ticks"][arm]])
                / 1000
                for arm in names
            },
        }
        if mode == "interleaved":
            threshold = percentile(
                [t for row in records for t in row["ticks"]["csharp"]]
            )
            summary[mode]["atCsharpP99"] = coincidence(records, threshold)
            summary[mode]["atOneMs"] = coincidence(records, 1_000_000)
        else:
            # Only these batches have a single writer between process counters.
            costs = {
                key: median(row["allocated"][key] for row in records) / data["count"]
                for key in names
            }
            other = next(key for key in REVISIONS if key != duplicate)
            summary[mode]["bytes"] = {
                duplicate: sqrt(costs[ARMS[0]] * costs[ARMS[1]]),
                other: costs[ARMS[2]],
                "csharp": costs["csharp"],
            }
    return summary


def summarize(folder, source, baseline, *, reverse_order=False):
    """Replay all reversed pairs and compare each native quantile with same-build noise."""
    builds, _, adapters, patches = inputs(source, baseline)
    current = builds["candidate"]
    client = read_json(folder / "inputs.json")["binaries"]["matrix.dll"]
    expected = {
        **current,
        "sources": matrix.sources(source, patches),
        "binaries": {**current["binaries"], "matrix.dll": client},
    }
    order = REVISIONS[::-1] if reverse_order else REVISIONS
    crossover.verify_manifest(folder, expected, order)
    launches = list(crossover.launches(order))
    trials = matrix.verified_trials(
        folder, source, patches, [name for name, _, _ in launches]
    )
    runtime = read_json(baseline / "candidate/concise/summary.json")["runtime"]
    metrics = {}
    control = {}
    details = {}
    for name, trial, duplicate in launches:
        data = trials[name]
        crossover.check_placement(data, duplicate, adapters, arms=ARMS)
        if runtime != {"postgres": data["postgresImage"], "dotnet": data["runtimes"]}:
            raise ValueError("Changed update runtime")
        metrics[name], control[name] = crossover.process_metrics(
            data,
            trial,
            dict.fromkeys(ARMS, "update"),
            duplicate,
            REVISIONS[0],
            arms=ARMS,
        )
        details[name] = counters(data, duplicate, metrics[name])
        batched_records = [
            row for row in data["samples"] if row["schedule"] == "batched"
        ]
        details[name]["batched"]["matrixDuplicateSpreads"] = duplicate_windows(
            batched_records, matrix.ROUNDS * len(matrix.TRIALS)
        )
    return {
        "revisions": {key: value["sdk"] for key, value in builds.items()},
        "calls": len(trials)
        * matrix.ROUNDS
        * basket.calls_per_schedule_block((*ARMS, "csharp")),
        "perProcess": metrics,
        "diagnostics": details,
        **crossover.pair_summary(metrics, REVISIONS),
        "againstCsharp": crossover.against_csharp(control),
        "bytesPerUpdate": {
            arm: median(run["batched"]["bytes"][arm] for run in details.values())
            for arm in (*REVISIONS, "csharp")
        },
    }
