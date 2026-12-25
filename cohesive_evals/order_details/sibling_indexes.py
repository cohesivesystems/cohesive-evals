"""Verify sibling lookups on populated child tables with different index layouts."""

from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import (
    basket,
    basket_latency,
    basket_tail,
    basket_variability,
    matrix,
    update_tail,
)
from cohesive_evals.order_details.fixture import plan_nodes
from cohesive_evals.order_details.load import percentile
from cohesive_evals.paired import compare

LAYOUTS = ("native", "heap", "ordinal")
ARMS = (*update_tail.ARMS, "csharp")
COUNT = 8


def launches():
    """Rotate database layout order across three independent launches per layout."""
    for index, trial in enumerate(matrix.TRIALS):
        for layout in LAYOUTS[index:] + LAYOUTS[:index]:
            yield f"{trial}-{layout}", index, layout


def inputs(source, baseline):
    """Reuse the exact SDK isolation, fixture and native dependencies of the paired study."""
    builds, provider, adapters, patches = update_tail.inputs(
        source, baseline, "sibling-join"
    )
    return (
        builds,
        provider,
        adapters,
        (*patches, source.parent / "siblings/join/layouts.patch"),
    )


def collect(source, original, work, baseline):
    """Build a single native comparison client and capture a fresh database per trial."""
    builds, provider, _, patches = inputs(source, baseline)
    client = basket_tail.build_from_manifests(
        source,
        original,
        work,
        builds,
        patches,
        provider.assemblies,
        variant="explicit",
        arms=("primary", "single"),
    )
    result = work / "results"
    result.mkdir()
    trials = {}
    for name, index, layout in launches():
        print("Sibling joins", name, flush=True)
        file = result / f"{name}.json.gz"
        matrix.capture_trial(client, work / name, file, index, layout)
        trials[file.name] = sha(file)
    dump(
        result / "inputs.json",
        {
            **builds["candidate"],
            "sources": matrix.sources(source, patches),
            "binaries": matrix.binaries(client),
            "trials": trials,
        },
    )
    return result


def plans(data, layout):
    """Check the captured SQL delta, child tables and result cardinality before timing."""
    server = data["server"]
    if (server["lineCount"], server["noteCount"]) != (8192, 3073):
        raise ValueError("Changed sibling population")
    commands = data["commands"]
    previous = commands["primary"]
    expected = previous
    if layout == "native":
        if previous.count('COLLATE "C"') != 4:
            raise ValueError("Changed reference predicates")
        expected = previous.replace('COLLATE "C"', 'COLLATE "default"')
    if (
        commands["clone"] != previous
        or commands["single"] != expected
        or not previous.endswith(" LIMIT 65")
        or set(commands) != set(ARMS)
        or set(server["plans"]) != set(ARMS)
        or set(server["backend"]) != set(ARMS)
    ):
        raise ValueError("Unexpected sibling join or limit")
    result = {}
    for arm, plan in server["plans"].items():
        nodes = list(plan_nodes(plan))
        tables = {node["Relation Name"] for node in nodes if "Relation Name" in node}
        if tables != {"orders", "lines", "notes"} or plan["Actual Rows"] != 24:
            raise ValueError("Unexpected sibling plan")
        result[arm] = {
            "medianUs": basket_latency.backend_median(server["backend"][arm]),
            "childIndexes": sorted(
                node["Index Name"]
                for node in nodes
                if node.get("Index Name") in ("line_ref", "note_ref")
            ),
            "scans": {
                node["Relation Name"]: node["Actual Loops"]
                for node in nodes
                if node.get("Relation Name") in ("lines", "notes")
            },
        }
    return result


def measurements(blocks):
    """Compare the candidate with each baseline load and C# within balanced blocks."""
    values = {arm: [block[arm] for block in blocks] for arm in ARMS}
    return {
        "medianUs": {key: median(times) for key, times in values.items()},
        "candidateVsBaseline": compare(values["single"], values["primary"]),
        "candidateVsClone": compare(values["single"], values["clone"]),
        "candidateVsCsharp": compare(values["single"], values["csharp"]),
    }


def summarize(folder, source, baseline):
    """Verify isolated SDKs and all measurements, reporting each physical layout separately."""
    builds, _, adapters, patches = inputs(source, baseline)
    manifest = read_json(folder / "inputs.json")
    candidate = builds["candidate"]
    if manifest["sdk"] != candidate["sdk"] or manifest["binaries"] != {
        **candidate["binaries"],
        "matrix.dll": manifest["binaries"]["matrix.dll"],
    }:
        raise ValueError("Changed sibling client dependencies")
    runtime = read_json(baseline / "candidate/explicit/summary.json")["runtime"]
    trials = matrix.verified_trials(
        folder, source, patches, [name for name, _, _ in launches()]
    )
    result = {"revisions": {key: value["sdk"] for key, value in builds.items()}}
    for layout in LAYOUTS:
        stats = {mode: [] for mode in basket.SCHEDULES}
        report = {"server": {}, "bytesPerRead": {}, "calls": 0}
        for index, trial in enumerate(matrix.TRIALS):
            data = trials[f"{trial}-{layout}"]
            basket_variability.check_placement(
                data, "baseline", adapters, arms=update_tail.ARMS
            )
            if data["layout"] != layout or runtime != {
                "postgres": data["postgresImage"],
                "dotnet": data["runtimes"],
            }:
                raise ValueError("Changed sibling layout or runtime")
            report["server"][trial] = plans(data, layout)
            strategies = dict.fromkeys(update_tail.ARMS, "siblings")
            for mode, ticks, _ in basket.verified_schedule(
                data, index, update_tail.ARMS, strategies, count=COUNT
            ):
                report["calls"] += sum(map(len, ticks.values()))
                stats[mode].append(ticks)
            effects = {mode: {} for mode in basket.SCHEDULES}
            counters = update_tail.counters(data, "baseline", effects)
            report["bytesPerRead"][trial] = counters["batched"]["bytes"]
        for mode, blocks in stats.items():
            report[mode] = {
                key: measurements(
                    [basket.block_statistics(block, metric) for block in blocks]
                )
                for key, metric in (("p50", median), ("p99", percentile))
            }
        result[layout] = report
    return result
