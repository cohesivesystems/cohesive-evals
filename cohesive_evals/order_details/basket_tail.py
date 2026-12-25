"""Compare the two pinned basket readers in alternating pairs of Linux processes."""

from shutil import copy2
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import basket, matrix
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.load import (
    build,
    build_output,
    percentile,
    read_trials,
)
from cohesive_evals.paired import TRIALS, compare

REVISIONS = ("rows", "integer")
BOXING = ("integer", "boxing")
TYPED = ("integer", "typed")
COMPARISONS = {
    "basket": REVISIONS,
    "boxing": BOXING,
    "typed": TYPED,
    "async": ("typed", "async"),
}
CLIENTS = ("concise", "shared")


def schedule(revisions=REVISIONS):
    """Match trial indices within adjacent pairs and reverse the leader on each pair."""
    for client in CLIENTS:
        for index, pair in enumerate(basket.PROCESSES):
            trial = index % len(TRIALS) if client == "concise" else index
            order = revisions if index % 2 == 0 else revisions[::-1]
            for revision in order:
                yield client, pair, trial, revision


def trial_name(client, pair, revision):
    """Identify one process independently of its position within the pair."""
    return f"{client}-{pair}-{revision}"


def original_builds(source, baseline, revisions):
    """Check the source patches and image settings before collecting or replaying trials."""
    for client in CLIENTS:
        patches = (
            basket.patches(source)
            if client == "shared"
            else matrix.authoring_patches(source, "authoring")
        )
        for revision in revisions:
            path = baseline / revision / client / "inputs.json"
            inputs = read_json(path)
            if (
                inputs["sources"] != matrix.sources(source, patches)
                or inputs["linux"] != matrix.IMAGE
                or inputs["postgres"] != matrix.POSTGRES
            ):
                raise ValueError(f"Changed basket inputs {path}")
            yield client, revision, inputs, sha(path)


def collect(source, original, work, baseline, *, revisions=REVISIONS):
    """Check all four original builds before starting any fresh database or client."""
    clients = {}
    builds = {}
    for client, revision, inputs, digest in original_builds(
        source, baseline, revisions
    ):
        name = f"{client}-{revision}"
        path = build_output(original / revision / client / source.name)
        if matrix.binaries(path) != inputs["binaries"]:
            raise ValueError(f"Changed basket client {name}")
        clients[name] = path
        builds[name] = digest

    result = work / "results"
    result.mkdir()
    trials = []
    for client, pair, trial, revision in schedule(revisions):
        name = trial_name(client, pair, revision)
        print("Basket tail", name, flush=True)
        args = ("basket",) if client == "shared" else ()
        target = result / f"{name}.json.gz"
        matrix.capture_trial(
            clients[f"{client}-{revision}"], work / name, target, trial, *args
        )
        trials.append({"name": name, "sha": sha(target)})
        dump(result / "inputs.json", {"builds": builds, "trials": trials})
    return result


def measurement(values, reader):
    """Summarize one process using its own C# samples in matching block order."""
    control = [block["csharp"] for block in values]
    candidate = [block[reader] for block in values]
    return {
        "sdk": median(candidate),
        "csharp": median(control),
        "ratio": compare(candidate, control)["pairedRatio"],
    }


def matrix_metrics(data, trial):
    """Validate the full nine-case sequence and retain basket timing and allocation."""
    blocks = [{} for _ in range(matrix.ROUNDS)]
    for (case, index, reader), values in matrix.batches(data, trial):
        if case == "basket":
            blocks[index][reader] = values
    return {
        metric: measurement(
            [{k: v[metric] for k, v in block.items()} for block in blocks], "sdk"
        )
        for metric in ("p50Us", "p99Us", "bytes")
    }


def shared_metrics(data, trial, definition):
    """Take nearest-rank p99 over all balanced calls per block, separately per reader."""
    groups = {key: [] for key in basket.SCHEDULES}
    for mode, block in basket.checked_blocks(
        data, trial, definition, statistic=percentile
    ):
        groups[mode].append(block)
    return {
        f"{mode}-{reader}": measurement(blocks, reader)
        for mode, blocks in groups.items()
        for reader in basket.SDK
    }


def paired_effects(pairs, metric, revisions=REVISIONS):
    """Compare candidate to previous once per adjacent process pair, retaining order effects."""
    previous, candidate = revisions
    control = [pair[previous][metric] for pair in pairs.values()]
    new = [pair[candidate][metric] for pair in pairs.values()]
    # Blocks share a client and database. Weight each pair of processes once.
    ratios = [
        item["ratio"] / ref["ratio"] for item, ref in zip(new, control, strict=True)
    ]
    return {
        "previousVsCsharp": median(item["ratio"] for item in control),
        "candidateVsCsharp": median(item["ratio"] for item in new),
        "pairedRatio": median(ratios),
        "candidateLower": sum(value < 1 for value in ratios),
        "previousFirst": median(ratios[::2]),
        "candidateFirst": median(ratios[1::2]),
        "rawSdkRatio": compare(
            [item["sdk"] for item in new], [item["sdk"] for item in control]
        )["pairedRatio"],
        "rawCsharpRatio": compare(
            [item["csharp"] for item in new], [item["csharp"] for item in control]
        )["pairedRatio"],
    }


def checked_manifest(folder, source, baseline, revisions=REVISIONS):
    """Bind launch order and fresh sample hashes to the four archived build manifests."""
    record = read_json(folder / "inputs.json")
    expected = {f"{client}-{revision}" for client in CLIENTS for revision in revisions}
    if set(record["builds"]) != expected:
        raise ValueError("Unexpected basket build pair")
    builds = {}
    seen = set()
    for client, revision, inputs, digest in original_builds(
        source, baseline, revisions
    ):
        key = f"{client}-{revision}"
        if record["builds"][key] != digest:
            raise ValueError(f"Changed basket build {key}")
        builds[key] = inputs
        seen.update(inputs["trials"].values())
    # The list is chronological. Sorting by filename would lose which SDK ran first.
    for entry, (client, pair, _, revision) in zip(
        record["trials"], schedule(revisions), strict=True
    ):
        name = trial_name(client, pair, revision)
        if (
            entry["name"] != name
            or entry["sha"] in seen
            or entry["sha"] != sha(folder / f"{name}.json.gz")
        ):
            raise ValueError(f"Changed, repeated or reordered trial {name}")
        seen.add(entry["sha"])
    return builds


def summarize(folder, source, baseline, *, revisions=REVISIONS):
    """Recompute both comparisons, rejecting changed client, runtime, projection or schedule."""
    builds = checked_manifest(folder, source, baseline, revisions)
    reference = baseline / revisions[0] / "concise"
    definitions = read_json(reference / "definitions.json")
    expected = matrix.replay(
        reference, source, patches=matrix.authoring_patches(source, "authoring")
    )
    commits = {}
    for revision in revisions:
        concise = baseline / revision / "concise"
        sdk = builds[f"concise-{revision}"]["sdk"]
        if (
            sdk in commits.values()
            or sdk != builds[f"shared-{revision}"]["sdk"]
            or read_json(concise / "definitions.json") != definitions
        ):
            raise ValueError("Expected distinct SDKs with identical query definitions")
        commits[revision] = sdk

    pairs = {key: {} for key in CLIENTS}
    for client, pair, trial, revision in schedule(revisions):
        name = trial_name(client, pair, revision)
        data = read_trials(folder, (name,))[name]
        inputs = builds[f"{client}-{revision}"]
        if (
            data["client"] != inputs["binaries"]["matrix.dll"]
            or data["postgresImage"] != expected["runtime"]["postgres"]
            or data["runtimes"] != expected["runtime"]["dotnet"]
        ):
            raise ValueError(f"Changed runtime or client in {name}")
        if client == "concise":
            if data["strategies"] != expected["strategies"]:
                raise ValueError("Changed matrix projection")
            metrics = matrix_metrics(data, trial)
        else:
            metrics = shared_metrics(data, trial, definitions["basket"])
        pairs[client].setdefault(pair, {})[revision] = metrics

    effects = {}
    for client, runs in pairs.items():
        keys = runs[basket.PROCESSES[0]][revisions[0]]
        effects[client] = {key: paired_effects(runs, key, revisions) for key in keys}
    return {"revisions": commits, "effects": effects, "pairs": pairs}


# The pinned C# probe uses the first comparison's directory names as wire
# labels. Resolve them to the selected builds in both staging and replay.
ADAPTER_ARMS = ("rows", "integer")
ADAPTERS = (ADAPTER_ARMS[0], "clone", ADAPTER_ARMS[1])


def adapter_patches(source):
    """Keep the original balanced schedule and change only how the readers bind."""
    return (*basket.patches(source), source.parent / "authoring/basket/adapters.patch")


def collect_adapters(source, original, work, baseline, *, revisions=REVISIONS):
    """Compile the crossover client against pinned DLLs, then isolate the two provider builds."""
    patches = adapter_patches(source)
    client = build_adapters(source, original, work, baseline, revisions, patches)
    sdk = read_json(baseline / revisions[1] / "shared/inputs.json")["sdk"]
    return matrix.capture_trials(
        source, client, work, sdk, patches, basket.PROCESSES, "basket"
    )


def build_adapters(
    source,
    original,
    work,
    baseline,
    revisions,
    patches,
    assemblies=(ADAPTER,),
    *,
    variant="shared",
    arms=ADAPTER_ARMS,
):
    """Verify both original builds and stage separate adapter loads in one client."""
    manifests = {
        revision: read_json(baseline / revision / variant / "inputs.json")
        for revision in revisions
    }
    return build_from_manifests(
        source,
        original,
        work,
        manifests,
        patches,
        assemblies,
        variant=variant,
        arms=arms,
    )


def build_from_manifests(
    source, original, work, manifests, patches, assemblies, *, variant, arms
):
    """Stage both pinned SDKs in manifest order, sharing the second build's dependencies."""
    revisions = tuple(manifests)
    reference = work / "reference"
    reference.mkdir()
    for revision, inputs in manifests.items():
        path = build_output(original / revision / variant / source.name)
        if matrix.binaries(path) != inputs["binaries"]:
            raise ValueError(f"Changed adapter source {revision}")
        if revision == revisions[1]:
            for name in inputs["binaries"]:
                if name != path.name:
                    copy2(path.parent / name, reference)
    client = build(source, work, patch=patches)
    for arm, revision in zip(arms, revisions, strict=True):
        path = build_output(original / revision / variant / source.name)
        target = client.parent / arm
        target.mkdir()
        for assembly in assemblies:
            copy2(path.parent / assembly, target)
    return client


def block_effects(blocks):
    """Compare block statistics with both independent preparations of the original adapter."""
    old, clone, new, csharp = (
        [block[name] for block in blocks] for name in (*ADAPTERS, "csharp")
    )
    reference = [(a + b) / 2 for a, b in zip(old, clone, strict=True)]
    return {
        "candidateVsControls": compare(new, reference),
        "candidateVsPrevious": compare(new, old),
        "candidateVsClone": compare(new, clone),
        "cloneVsPrevious": compare(clone, old),
        "candidateVsCsharp": compare(new, csharp),
        "controlsVsCsharp": compare(reference, csharp),
        "differenceUs": median(a - b for a, b in zip(new, reference, strict=True)),
    }


def adapter_summary(
    folder, source, baseline, *, revisions=REVISIONS, statistic=percentile
):
    """Verify loaded adapters and compare the requested quantile within each process and block."""
    original = {
        arm: read_json(baseline / revision / "shared/inputs.json")
        for arm, revision in zip(ADAPTER_ARMS, revisions, strict=True)
    }
    inputs = read_json(folder / "inputs.json")
    previous, candidate = ADAPTER_ARMS
    expected = original[candidate]
    if inputs["sdk"] != expected["sdk"] or inputs["binaries"] != {
        **expected["binaries"],
        "matrix.dll": inputs["binaries"]["matrix.dll"],
    }:
        raise ValueError("Changed common dependencies")
    hashes = {key: value["binaries"][ADAPTER] for key, value in original.items()}
    hashes["clone"] = hashes[previous]
    if hashes[candidate] == hashes[previous]:
        raise ValueError("Expected different adapter binaries")
    definition = read_json(baseline / revisions[1] / "concise/definitions.json")[
        "basket"
    ]
    runtime = read_json(baseline / revisions[1] / "concise/summary.json")["runtime"]
    trials = matrix.verified_trials(
        folder, source, adapter_patches(source), basket.PROCESSES
    )
    combined = {mode: [] for mode in basket.SCHEDULES}
    processes = {}
    for index, (name, data) in enumerate(trials.items()):
        if (
            data["adapters"] != hashes
            or data["postgresImage"] != runtime["postgres"]
            or data["runtimes"] != runtime["dotnet"]
        ):
            raise ValueError(f"Changed loaded adapters or runtime in {name}")
        groups = {mode: [] for mode in basket.SCHEDULES}
        for mode, block in basket.checked_blocks(
            data, index, definition, statistic=statistic, sdk=ADAPTERS
        ):
            groups[mode].append(block)
            combined[mode].append(block)
        processes[name] = {
            mode: block_effects(blocks) for mode, blocks in groups.items()
        }
    return {
        "revisions": {
            revision: original[arm]["sdk"]
            for arm, revision in zip(ADAPTER_ARMS, revisions, strict=True)
        },
        "perProcess": processes,
        **{mode: block_effects(blocks) for mode, blocks in combined.items()},
    }
