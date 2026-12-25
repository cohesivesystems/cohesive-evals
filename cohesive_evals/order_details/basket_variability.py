"""Measure basket p50 and p99 with the same binaries in both positions and identical-reader controls."""

from dataclasses import dataclass
from math import sqrt
from shutil import copytree
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import basket, basket_tail, matrix
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.load import build_output, percentile

ASYNC = basket_tail.COMPARISONS["async"]
PREVIOUS, CANDIDATE = ASYNC
STATEMENT = ("baseline", "candidate")


@dataclass(frozen=True)
class Provider:
    """Identify the assemblies isolated and hashed by the crossover client."""

    assemblies: tuple[str, ...] = (ADAPTER,)
    patch: str | None = None

    def identity(self, hashes):
        """Match the ordered file digests recorded by the client, failing on missing DLLs."""
        return "/".join(hashes[name] for name in self.assemblies)


POSTGRES = Provider()
WITH_SQL = Provider(
    (ADAPTER, "Cohesive.Adapters.Sql.dll"), "parameters/assemblies.patch"
)


def launches(revisions=ASYNC):
    """Use each preparation order twice and alternate the first layout across pairs."""
    for index, pair in enumerate(basket.PROCESSES):
        order = revisions if index % 2 == 0 else reversed(revisions)
        for duplicate in order:
            yield f"{pair}-duplicate-{duplicate}", index, duplicate


def reference(baseline):
    """Pin the already published crossover harness and both distinct adapter assemblies."""
    folder = baseline / CANDIDATE / "tail/adapters"
    inputs = read_json(folder / "inputs.json")
    return inputs, adapter_hashes(baseline, ASYNC)


def adapter_hashes(baseline, revisions, provider=POSTGRES):
    """Reject a comparison that loads the same provider on both sides."""
    adapters = {
        revision: provider.identity(
            read_json(baseline / revision / "shared/inputs.json")["binaries"]
        )
        for revision in revisions
    }
    if len(set(adapters.values())) != 2:
        raise ValueError("Expected two distinct basket adapters")
    return adapters


def collect(source, original, work, baseline):
    """Reuse the pinned client and exchange only the two isolated adapter DLLs between layouts."""
    inputs, adapters = reference(baseline)
    client = build_output(original / source.name)
    sources = matrix.sources(source, basket_tail.adapter_patches(source))
    if matrix.binaries(client) != inputs["binaries"] or inputs["sources"] != sources:
        raise ValueError("Changed basket crossover client")
    return run_layouts(client, work, inputs, adapters)


def run_layouts(
    client,
    work,
    inputs,
    adapters,
    provider=POSTGRES,
    *,
    arms=basket_tail.ADAPTER_ARMS,
    operation="basket",
):
    """Exchange the isolated assemblies and alternate which revision is measured twice."""
    previous, candidate = adapters
    repeated, single = arms
    paths = {}
    for arm, revision in ((repeated, previous), (single, candidate)):
        path = client.parent / arm
        hashes = {name: sha(path / name) for name in provider.assemblies}
        if provider.identity(hashes) != adapters[revision]:
            raise ValueError("Changed crossover adapter")
        paths[revision] = path

    # The conventional arm stays in the default load context in both layouts.
    swapped = work / "swapped"
    copytree(client.parent, swapped)
    copytree(paths[previous], swapped / single, dirs_exist_ok=True)
    copytree(paths[candidate], swapped / repeated, dirs_exist_ok=True)
    clients = {previous: client, candidate: swapped / client.name}
    result = work / "results"
    result.mkdir()
    trials = {}
    for name, index, duplicate in launches((previous, candidate)):
        print(operation, "crossover", name, flush=True)
        target = result / f"{name}.json.gz"
        matrix.capture_trial(clients[duplicate], work / name, target, index, operation)
        trials[target.name] = sha(target)
        dump(
            result / "inputs.json", {**inputs, "trials": trials, "order": list(trials)}
        )
    return result


def contrast(
    ticks, duplicate, statistic, previous=PREVIOUS, *, arms=basket_tail.ADAPTERS
):
    """Compare one quantile in the new/old direction and measure unsigned same-DLL variation."""
    repeated, copy, other = arms
    first = statistic(ticks[repeated])
    clone = statistic(ticks[copy])
    single = statistic(ticks[other])
    # Geometric means weight equal and opposite multiplicative effects equally.
    ratio = single / sqrt(first * clone)
    return (
        ratio if duplicate == previous else 1 / ratio,
        max(first, clone) / min(first, clone),
    )


def process_metrics(
    data, trial, strategies, duplicate, previous, *, arms=basket_tail.ADAPTERS
):
    """Compute three p99 estimates from identical requests, preserving each schedule separately."""
    primary, clone, other = arms
    groups = {mode: [] for mode in basket.SCHEDULES}
    for mode, ticks, records in basket.verified_schedule(data, trial, arms, strategies):
        groups[mode].append((ticks, records))
    result = {}
    comparison = {}
    for mode, blocks in groups.items():
        pooled = {
            arm: [tick for ticks, _ in blocks for tick in ticks[arm]]
            for arm in (*arms, "csharp")
        }
        comparison[mode] = {}
        for metric, quantile in (("p50", median), ("p99", percentile)):
            control = quantile(pooled["csharp"])
            repeated = sqrt(quantile(pooled[primary]) * quantile(pooled[clone]))
            single = quantile(pooled[other])
            old, new = (
                (repeated, single) if duplicate == previous else (single, repeated)
            )
            comparison[mode][metric] = {
                "previousVsCsharp": old / control,
                "candidateVsCsharp": new / control,
                "deltaUs": (new - old) / 1000,
            }
        windows = {
            "batchP99": [
                contrast(record["ticks"], duplicate, percentile, previous, arms=arms)
                for _, records in blocks
                for record in records
            ],
            "blockP99": [
                contrast(ticks, duplicate, percentile, previous, arms=arms)
                for ticks, _ in blocks
            ],
            "processP99": [
                contrast(pooled, duplicate, percentile, previous, arms=arms)
            ],
            "processP50": [contrast(pooled, duplicate, median, previous, arms=arms)],
        }
        result[mode] = {}
        for key, values in windows.items():
            effects, spreads = zip(*values, strict=True)
            result[mode][key] = {
                "newVsOld": median(effects),
                "duplicateSpread": median(spreads),
            }
    return result, comparison


def pair_summary(processes, revisions=ASYNC):
    """Cancel position effects within each reversed pair before summarizing independent launches."""
    previous, candidate = revisions
    result = {}
    for mode in basket.SCHEDULES:
        groups = {}
        for name, index, duplicate in launches(revisions):
            pair = basket.PROCESSES[index]
            for key, values in processes[name][mode].items():
                groups.setdefault(key, {}).setdefault(pair, {})[duplicate] = values
        result[mode] = {}
        for key, pairs in groups.items():
            ratios = {
                pair: sqrt(arms[previous]["newVsOld"] * arms[candidate]["newVsOld"])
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
                    for revision in revisions
                },
                "duplicateSpread": median(
                    values["duplicateSpread"]
                    for arms in pairs.values()
                    for values in arms.values()
                ),
            }
    return result


def check_placement(data, duplicate, adapters, *, arms=basket_tail.ADAPTERS):
    """Verify both independent loads of the duplicated version and the single opposing load."""
    primary, clone, single = arms
    (other,) = set(adapters) - {duplicate}
    if data["adapters"] != {
        primary: adapters[duplicate],
        clone: adapters[duplicate],
        single: adapters[other],
    }:
        raise ValueError("Changed adapter placement")


def summarize(folder, source, baseline):
    """Reject changed builds, duplicate trials, incorrect placement or runtime drift on replay."""
    inputs, adapters = reference(baseline)
    verify_manifest(folder, inputs, ASYNC)
    definition = read_json(baseline / CANDIDATE / "concise/definitions.json")["basket"]
    strategies = {key: {**definition, "compiled": True} for key in basket_tail.ADAPTERS}
    result, _ = replay(
        folder,
        source,
        baseline,
        adapters,
        strategies,
        basket_tail.adapter_patches(source),
    )
    return result


def verify_manifest(folder, inputs, revisions):
    """Reject missing, repeated or reordered trials and changed client dependencies."""
    current = read_json(folder / "inputs.json")
    names = [name for name, _, _ in launches(revisions)]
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


def replay(folder, source, baseline, adapters, strategies, patches):
    """Pair opposite layouts only after checking binaries, declarations and runtime."""
    previous, candidate = revisions = tuple(adapters)
    names = [name for name, _, _ in launches(revisions)]
    trials = matrix.verified_trials(folder, source, patches, names)
    runtime = read_json(baseline / candidate / "concise/summary.json")["runtime"]
    processes = {}
    control = {}
    for name, index, duplicate in launches(revisions):
        data = trials[name]
        check_placement(data, duplicate, adapters)
        if runtime != {"postgres": data["postgresImage"], "dotnet": data["runtimes"]}:
            raise ValueError(f"Changed runtime in {name}")
        processes[name], control[name] = process_metrics(
            data, index, strategies, duplicate, previous
        )
    return {
        "revisions": {
            r: read_json(baseline / r / "shared/inputs.json")["sdk"] for r in adapters
        },
        "calls": len(trials)
        * matrix.ROUNDS
        * basket.calls_per_schedule_block((*basket_tail.ADAPTERS, "csharp")),
        "perProcess": processes,
        **pair_summary(processes, revisions),
    }, control


def statement_patches(source, provider):
    """Associate compiled SQL with its loaded assembly across both preparation orders."""
    identity = source.parent / "authoring/basket/statement/identity.patch"
    patches = (*basket_tail.adapter_patches(source), identity)
    if provider.patch:
        patches += (identity.parent.parent / provider.patch,)
    return patches


def statement_inputs(source, baseline, client_hash, provider, *, same_statement):
    """Pin shared dependencies to the candidate and require matching logical basket queries."""
    adapters = adapter_hashes(baseline, STATEMENT, provider)
    strategies = {}
    for revision, digest in adapters.items():
        root = baseline / revision
        inputs = read_json(root / "shared/inputs.json")
        for arm in ("explicit", "concise"):
            if read_json(root / arm / "inputs.json")["sdk"] != inputs["sdk"]:
                raise ValueError("Mismatched statement revision")
            definition = read_json(root / arm / "definitions.json")["basket"]
            expected = {**definition, "compiled": True}
            if strategies.setdefault(digest, expected) != expected:
                raise ValueError("Changed statement across authoring APIs")

    old, new = strategies.values()
    if same_statement:
        if old != new:
            raise ValueError("Decoder comparison changed the SQL or artifact")
    elif old["query"] != new["query"] or old["sql"] == new["sql"]:
        raise ValueError("Expected a SQL change on the same logical query")
    candidate = read_json(baseline / STATEMENT[1] / "shared/inputs.json")
    manifest = {
        **candidate,
        "sources": matrix.sources(source, statement_patches(source, provider)),
        "binaries": {**candidate["binaries"], "matrix.dll": client_hash},
    }
    return manifest, adapters, strategies


def collect_statement(
    source, original, work, baseline, *, provider=POSTGRES, same_statement=False
):
    """Build one crossover client and measure both adapter placements on fresh databases."""
    client = basket_tail.build_adapters(
        source,
        original,
        work,
        baseline,
        STATEMENT,
        statement_patches(source, provider),
        provider.assemblies,
    )
    inputs, adapters, _ = statement_inputs(
        source, baseline, sha(client), provider, same_statement=same_statement
    )
    if matrix.binaries(client) != inputs["binaries"]:
        raise ValueError("Changed statement dependencies")
    return run_layouts(client, work, inputs, adapters, provider)


def summarize_statement(
    folder, source, baseline, *, provider=POSTGRES, same_statement=False
):
    """Require the recorded query, SQL, artifact and adapter digest in both directions."""
    client_hash = read_json(folder / "inputs.json")["binaries"]["matrix.dll"]
    inputs, adapters, strategies = statement_inputs(
        source, baseline, client_hash, provider, same_statement=same_statement
    )
    verify_manifest(folder, inputs, STATEMENT)
    result, control = replay(
        folder,
        source,
        baseline,
        adapters,
        strategies,
        statement_patches(source, provider),
    )
    result["againstCsharp"] = against_csharp(control)
    return result


def against_csharp(control):
    """Give each launch equal weight across both layouts when comparing with C#."""
    return {
        mode: {
            metric: {
                key: median(run[mode][metric][key] for run in control.values())
                for key in ("previousVsCsharp", "candidateVsCsharp", "deltaUs")
            }
            for metric in ("p50", "p99")
        }
        for mode in basket.SCHEDULES
    }
