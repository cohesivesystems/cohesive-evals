"""Compare native operation tails under shared PostgreSQL load with an independently loaded duplicate."""

from dataclasses import dataclass
from itertools import batched
from math import sqrt
from shutil import copytree, ignore_patterns
from statistics import median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import (
    basket,
    basket_tail,
    matrix,
    writes,
)
from cohesive_evals.order_details import (
    basket_variability as crossover,
)
from cohesive_evals.order_details.load import percentile
from cohesive_evals.runtime import run

REVISIONS = ("baseline", "candidate")
ARMS = ("primary", "clone", "single")


@dataclass(frozen=True)
class TailStudy:
    """Pair an operation with its matrix control and optional repeat.

    Earlier studies have split dependencies and a smaller summary.
    Later archives group both builds and retain per-arm C# comparisons.
    """

    operation: str
    control: str | None = "write-reuse"
    matched: str = "{revision}/matched"
    split_archive: bool = False
    patch: str | None = None
    repeat: str | None = None
    is_read: bool = False


MATCHED_STUDIES = {
    "sibling-join": TailStudy(
        "siblings",
        control=None,
        matched="{revision}/explicit",
        patch="result/siblings/siblings.patch",
        is_read=True,
    ),
    "siblings": TailStudy(
        "siblings",
        control="write-typed",
        matched="{revision}/write-typed",
        repeat="latency/{revision}",
        patch="result/siblings/siblings.patch",
        is_read=True,
    ),
    "insert": TailStudy(
        "insert", matched="state/{revision}/matched", split_archive=True
    ),
    "optimistic": TailStudy(
        "optimistic", matched="state/{revision}/matched", split_archive=True
    ),
    "transaction": TailStudy(
        "transaction", patch="execution/latency/transaction.patch"
    ),
    "typed-insert": TailStudy(
        "insert",
        control="write-typed",
        matched="{revision}/write-typed",
    ),
}


def roots(baseline, study):
    """Locate both dependencies, including the first studies' split archive."""
    if study == "update":
        return {key: baseline / key / "concise" for key in REVISIONS}
    if study not in MATCHED_STUDIES:
        raise ValueError("Unknown operation crossover")
    if not MATCHED_STUDIES[study].split_archive:
        return {key: baseline / key / "explicit" for key in REVISIONS}
    return {
        "baseline": baseline / "commands/candidate/explicit",
        "candidate": baseline / "state/candidate/explicit",
    }


def inputs(source, baseline, study="update"):
    """Pin both full SDK distributions, requiring the original matrix and identical driver."""
    builds = {}
    declarations = (
        matrix.authoring_patches(source, "authoring") if study == "update" else ()
    )
    for revision, root in roots(baseline, study).items():
        matrix.replay(root, source, patches=declarations)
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
        raise ValueError("Expected distinct SDK builds")
    shared = set(current["binaries"]) - set(names) - {"matrix.dll"}
    if any(
        builds["baseline"]["binaries"][name] != current["binaries"][name]
        for name in shared
    ):
        raise ValueError("Changed shared driver")
    patches = (*declarations, source.parent / "writes/tail/update.patch")
    if study in MATCHED_STUDIES:
        recipe = MATCHED_STUDIES[study]
        if not recipe.is_read:
            patches = (
                *matrix.writer_patches(source, recipe.control),
                *patches,
                source.parent / "writes/latency/workloads.patch",
            )
        if recipe.patch:
            patches = (*patches, source.parent / "writes" / recipe.patch)
    return builds, provider, adapters, patches


def collect(source, original, work, baseline, *, study="update"):
    """Build one shared client and rotate the two isolated SDKs through reversed pairs."""
    builds, provider, adapters, patches = inputs(source, baseline, study)
    arms = (ARMS[0], ARMS[2])
    fixture = source
    client_patches = patches
    recipe = MATCHED_STUDIES.get(study)
    variant = "explicit" if recipe else "concise"
    operation = recipe.operation if recipe else study
    if recipe and not recipe.is_read:
        # Apply just the writer hunk. The crossover owns the reference directory
        # and isolated assembly loading, including its own project patch.
        fixture = work / "fixture" / source.name
        copytree(source, fixture, ignore=ignore_patterns("bin", "obj"))
        reuse, *remaining = patches
        run("git", "apply", "--include=Writes.cs", reuse, cwd=fixture)
        client_patches = tuple(remaining)
    client = basket_tail.build_from_manifests(
        fixture,
        original,
        work,
        builds,
        client_patches,
        provider.assemblies,
        variant=variant,
        arms=arms,
    )
    manifest = {
        **builds["candidate"],
        "sources": matrix.sources(source, patches),
        "binaries": matrix.binaries(client),
    }
    return crossover.run_layouts(
        client, work, manifest, adapters, provider, arms=arms, operation=operation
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
    """Count SDK tails beside slow C# calls and after a circular half-window shift."""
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


def matrix_windows(records, size):
    """Compute each arm's median paired p99 ratio to C# in complete matrix-sized windows."""
    for group in batched(records, size, strict=True):
        control = [percentile(row["ticks"]["csharp"]) for row in group]
        yield {
            arm: median(
                percentile(row["ticks"][arm]) / reference
                for row, reference in zip(group, control, strict=True)
            )
            for arm in ARMS
        }


def duplicate_spread(ratios):
    """Return the multiplicative spread between independent copies of the same SDK."""
    first, second = (ratios[arm] for arm in ARMS[:2])
    return max(first, second) / min(first, second)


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
                    raise ValueError(f"Invalid {mode} crossover {field}")
            # Exclude the entire four-arm permutation for the sensitivity
            # check. Never selectively drop one arm's outliers.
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
            # Only these batches have a single arm between process counters.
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


def matched_diagnostics(details, ratios):
    """Compare same-build noise with the earlier alert and count coincident slow calls."""
    spreads = [
        spread
        for run in details.values()
        for spread in run["batched"]["matrixDuplicateSpreads"]
    ]
    # The duplicate spread is unsigned. Compare multiplicative magnitudes in
    # either direction and report the signed historical ratio separately.
    change = ratios["candidate"] / ratios["baseline"]
    threshold = max(change, 1 / change)
    result = {
        "priorNewVsOld": change,
        "duplicateWindows": len(spreads),
        "atLeastPriorMagnitude": sum(spread >= threshold for spread in spreads),
        "medianSpread": median(spreads),
        "largestSpread": max(spreads),
    }
    for key in ("atCsharpP99", "atOneMs"):
        records = [run["interleaved"][key] for run in details.values()]
        result[key] = {
            field: sum(row[field] for row in records)
            for field in ("sdkCalls", "sameCycle", "shifted")
        }
        result[key]["moreAlignedProcesses"] = sum(
            row["sameCycle"] > row["shifted"] for row in records
        )
    return result


def prior_ratios(source, baseline, study):
    """Recompute the original p99 ratios against the same conventional implementation."""
    recipe = MATCHED_STUDIES[study]
    ratios = {}
    for key, root in roots(baseline, study).items():
        folder = baseline / recipe.matched.format(revision=key)
        if recipe.control is None:
            result = matrix.replay(folder, source)
        else:
            result = writes.reuse_summary(folder, source, root, study=recipe.control)
        if recipe.repeat:
            # Compare to the actual alert while pinning the executable to its original build.
            repeat = baseline / recipe.repeat.format(revision=key)
            result = matrix.repeat_summary(repeat, source, folder)
        ratios[key] = result["cases"][recipe.operation]["p99Us"]["pairedRatio"]
    return ratios


def summarize(folder, source, baseline, *, reverse_order=False, study="update"):
    """Replay all reversed pairs and compare each native quantile with same-build noise."""
    recipe = MATCHED_STUDIES.get(study)
    operation = recipe.operation if recipe else study
    builds, _, adapters, patches = inputs(source, baseline, study)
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
    runtime = read_json(roots(baseline, study)["candidate"] / "summary.json")["runtime"]
    metrics = {}
    control = {}
    details = {}
    for name, trial, duplicate in launches:
        data = trials[name]
        crossover.check_placement(data, duplicate, adapters, arms=ARMS)
        if runtime != {"postgres": data["postgresImage"], "dotnet": data["runtimes"]}:
            raise ValueError("Changed crossover runtime")
        if data["strategies"] != dict.fromkeys(ARMS, operation):
            raise ValueError("Changed crossover operation")
        metrics[name], control[name] = crossover.process_metrics(
            data,
            trial,
            dict.fromkeys(ARMS, operation),
            duplicate,
            REVISIONS[0],
            arms=ARMS,
        )
        details[name] = counters(data, duplicate, metrics[name])
        batched_records = [
            row for row in data["samples"] if row["schedule"] == "batched"
        ]
        windows = list(
            matrix_windows(batched_records, matrix.ROUNDS * len(matrix.TRIALS))
        )
        details[name]["batched"]["matrixDuplicateSpreads"] = [
            duplicate_spread(window) for window in windows
        ]
        if recipe and not recipe.split_archive:
            # Keep ratios to C# separate from the direct comparison between SDKs.
            # Each copy is a separate arm, sharing a process and denominator.
            details[name]["batched"]["matrixVsCsharp"] = windows
    cost_key = "bytesPerUpdate" if operation == "update" else "bytesPerWrite"
    if recipe and recipe.is_read:
        cost_key = "bytesPerRead"
    result = {
        "revisions": {key: value["sdk"] for key, value in builds.items()},
        "calls": len(trials)
        * matrix.ROUNDS
        * basket.calls_per_schedule_block((*ARMS, "csharp")),
        "perProcess": metrics,
        "diagnostics": details,
        **crossover.pair_summary(metrics, REVISIONS),
        "againstCsharp": crossover.against_csharp(control),
        cost_key: {
            arm: median(run["batched"]["bytes"][arm] for run in details.values())
            for arm in (*REVISIONS, "csharp")
        },
    }
    if recipe:
        result["operation"] = operation
        result["sensitivity"] = matched_diagnostics(
            details, prior_ratios(source, baseline, study)
        )
    return result
