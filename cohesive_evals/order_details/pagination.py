"""Isolate SQL ordering and provider allocation costs for the checked page workload."""

import gzip
import json
import re
import shutil
from dataclasses import dataclass
from statistics import mean, median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, percentile, read_trials
from cohesive_evals.order_details.matrix import (
    COUNT,
    ROUNDS,
    WrongResult,
    execute,
    replay,
    sources,
)
from cohesive_evals.order_details.placement import IMAGE, runner
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.postgres import IMAGE as POSTGRES
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

CURSORS = [512, 1021, 1024, 0]
ROTATION_STUDIES = ("tail-rotation", "tail-reverse", "tail-phases")
# Archive filenames and command modes must agree with the instrumented client.
RETURN_CROSSOVERS = ("return-cross", "return-direct-cross")
RETURN_DIRECT = ("return-direct", "return-direct-cross")
RETURN_STUDIES = ("return-path", "return-alloc", "return-direct", *RETURN_CROSSOVERS)


@dataclass(frozen=True, kw_only=True)
class PageComparison:
    """Pin SDK controls, timing boundaries, workload, rotation and report grouping."""

    controls: dict[str, str]
    rows: bool = False
    distinct: bool = False
    by_size: bool = False
    order_patch: str | None = None


FIELD_CONTROLS = {
    "pooled": "36bad54a5189828a7d5fee1747c1835b56d7b740",
    "folded": "26569643c7ae2c3018256cd8ebea7fe6095f5eb4",
}
STREAM_CONTROLS = {
    "pooled": "dadc2ea6948838280efb9b50ecfe5a71818d8699",
    "folded": FIELD_CONTROLS["pooled"],
}
BUFFER_CONTROLS = {
    "pooled": "fda7778420346d45f5b7f49b1a2f06acfeed7d5f",
    "folded": STREAM_CONTROLS["pooled"],
}
TAIL_CONTROLS = {
    "pooled": "8749e2cbbea7e1e46ce9f70318dc048f316ed691",
    "folded": BUFFER_CONTROLS["pooled"],
}
# The collection control shares binary staging and the rotation with pages.
# Its workload names replace the cursor sequence when grouping timed calls.
COLLECTION_STUDIES = {"tail-relations": ["basket", "siblings"]}
SIZE_CONTROLS = {
    "tail-sizes": {"merged": TAIL_CONTROLS["pooled"]},
    "page-sizes": {"merged": STREAM_CONTROLS["pooled"]},
    "page-buffer": {"merged": BUFFER_CONTROLS["pooled"]},
}
PAGE_STUDIES = {
    "tail-swapped": PageComparison(
        controls=TAIL_CONTROLS, by_size=True, order_patch="page-tail/swap.patch"
    ),
    "tail-pair": PageComparison(by_size=True, controls=TAIL_CONTROLS, rows=True),
    "tail-cross": PageComparison(by_size=True, controls=TAIL_CONTROLS),
    "tail-distinct-cross": PageComparison(
        by_size=True, controls=TAIL_CONTROLS, distinct=True
    ),
    "buffer-cross": PageComparison(controls=BUFFER_CONTROLS),
    "buffer-distinct-cross": PageComparison(controls=BUFFER_CONTROLS, distinct=True),
    "field-pair": PageComparison(controls=FIELD_CONTROLS, rows=True),
    "field-cross": PageComparison(controls=FIELD_CONTROLS),
    "distinct-pair": PageComparison(controls=FIELD_CONTROLS, rows=True, distinct=True),
    "distinct-cross": PageComparison(controls=FIELD_CONTROLS, distinct=True),
    "stream-pair": PageComparison(controls=STREAM_CONTROLS, rows=True),
    "stream-cross": PageComparison(controls=STREAM_CONTROLS),
    "stream-distinct-pair": PageComparison(
        controls=STREAM_CONTROLS, rows=True, distinct=True
    ),
    "stream-distinct-cross": PageComparison(controls=STREAM_CONTROLS, distinct=True),
}
ROW_TIMINGS = {"loop-pair", *(name for name, spec in PAGE_STUDIES.items() if spec.rows)}
WHOLE_PAGE = set(PAGE_STUDIES) - ROW_TIMINGS
PROBE_MODES = {
    "pagination": "page",
    "scalars": "scalars",
    "decoder": "decoder",
    "page-session": "session",
    **{study: study for study in RETURN_STUDIES},
    "pool-read": "pool-read",
    "page-cost": "page-cost",
    "page-finish": "page-finish",
    "page-fields": "page-fields",
    "page-wire": "page-wire",
    "page-tail": "page-tail",
    **{study: study for study in ROTATION_STUDIES},
    **{study: study for study in COLLECTION_STUDIES},
    **{study: study for study in SIZE_CONTROLS},
    "page-reader": "page-reader",
    **{study: study for study in PAGE_STUDIES},
    "pool-cross": "pool-cross",
    "decode-cross": "decode-cross",
    "page-cross": "page-cross",
    "project-base": "project-base",
    "project-pair": "project-pair",
    "project-cross": "project-cross",
    "loop-pair": "loop-pair",
    "finish-cross": "finish-cross",
    "fold-cross": "fold-cross",
    "buffers": "buffers",
    "integers": "integers",
    "command": "command",
    "row-loop": "row-loop",
    "text-read": "text-read",
    "text-pair": "text-pair",
    "crossover": "crossover",
    "command-cross": "command-cross",
    "row-cross": "row-cross",
    "text-cross": "text-cross",
}


def collect(source, sdk, work, baseline):
    """Replay a captured page query with only null placement changed, outside normal trials."""
    return collect_probe(source, sdk, work, baseline, "pagination")


def collect_scalars(source, sdk, work, baseline):
    """Measure allocation sites with identical page data and two acquisition methods."""
    return collect_probe(source, sdk, work, baseline, "scalars")


def collect_sessions(source, sdk, work, baseline):
    """Compare independent typed statements with and without retained commands."""
    return collect_probe(source, sdk, work, baseline, "page-session")


def collect_buffers(source, sdk, work, baseline):
    """Count synchronous storage allocations on the matched page readers."""
    return collect_probe(source, sdk, work, baseline, "buffers")


def collect_integers(source, sdk, work, baseline):
    """Separate provider task allocation from integer boxing on the matched readers."""
    return collect_probe(source, sdk, work, baseline, "integers")


def collect_decoder(source, sdk, work, baseline):
    """Time decoder variants on one connection using a disposable instrumented SDK."""
    return collect_probe(source, sdk, work, baseline, "decoder")


# Historical builds for the balanced comparison with the selected matrix revision.
CONTROLS = {
    "copy": "d5f1783e0b215b7223118178a38bef31f9efd793",
    "reuse": "565be2522cd24995009c639c678e6a5bc50bd26f",
}


COMMAND_CONTROLS = {
    "boxed": "535505c83af4662c71b5b14fd773a3a257929955",
    "unboxed": "da9f30dcf7b521566187de306b9a5389c09d0a6f",
}


MERGED = "e2febcd5ad0fa59f95d051dded024c2232255d0f"
POOLED = "6691cf695cf2dac666708d56cc7e773753c90697"
# Repeat the final comparison in three more independent client/database pairs.
CONFIRMATION = ("fourth", "fifth", "sixth")
FINISH_CONTROLS = {
    "pooled": POOLED,
    "folded": FIELD_CONTROLS["folded"],
}
PROJECT_CONTROLS = {
    "inline": "fff4a042c5dfb33b5544fd77db770ae45ad796c5",
    "folded": FINISH_CONTROLS["folded"],
}
PROJECTION_PROBES = {"project-base": "finish-cross", "project-pair": "project-cross"}
CROSSOVER_CONTROLS = {
    "page-reader": {},
    **{study: {"pooled": TAIL_CONTROLS["pooled"]} for study in ROTATION_STUDIES},
    **{study: TAIL_CONTROLS for study in COLLECTION_STUDIES},
    **SIZE_CONTROLS,
    **{name: spec.controls for name, spec in PAGE_STUDIES.items()},
    "project-base": FINISH_CONTROLS,
    "project-pair": PROJECT_CONTROLS,
    "project-cross": PROJECT_CONTROLS,
    "loop-pair": FINISH_CONTROLS,
    "finish-cross": FINISH_CONTROLS,
    "fold-cross": {
        "pooled": POOLED,
        "terminal": "14984d9d6c4ebc40487fbf8b565749ed23e87e19",
    },
    "page-cross": {
        "pooled": POOLED,
        "decoder": "dd59f5259f1fa564433e51cb29ddb581f3844271",
    },
    "decode-cross": {
        "merged": MERGED,
        "pooled": POOLED,
    },
    "pool-cross": {
        "inline": "94685fae69e5cbacb9cf94d46ea70996927483bd",
        "merged": MERGED,
    },
    "command-cross": COMMAND_CONTROLS,
    "row-cross": {
        "unboxed": COMMAND_CONTROLS["unboxed"],
        "bound": "9c9cec0481e2dca884774e3bddcbb3ee6331b3dd",
    },
    "text-cross": {
        "bound": "9c9cec0481e2dca884774e3bddcbb3ee6331b3dd",
        "inline": "94685fae69e5cbacb9cf94d46ea70996927483bd",
    },
}


def collect_page_cost(source, sdk, work, baseline):
    """Time generated and flat statements using the same provider replay."""
    return collect_probe(source, sdk, work, baseline, "page-cost")


def collect_finish(source, sdk, work, baseline):
    """Time the intervals following reader acquisition on each checked page."""
    return collect_probe(source, sdk, work, baseline, "page-finish")


def collect_loop_pair(source, sdk, work, baseline):
    """Interleave identically timed row loops across three isolated SDK builds."""
    return collect_probe(source, sdk, work, baseline, "loop-pair")


def summarize_loop_pair(folder, source, baseline):
    """Pair row-loop percentiles across revisions within each round."""
    return repeated_crossover(folder, source, baseline, "loop-pair")


def collect_finish_cross(source, sdk, work, baseline):
    """Rotate both pooled controls and the new reader against C#."""
    return collect_probe(source, sdk, work, baseline, "finish-cross")


def summarize_finish_cross(folder, source, baseline):
    """Verify the six independent comparisons before combining paired rounds."""
    return repeated_crossover(folder, source, baseline, "finish-cross")


def collect_fold_cross(source, sdk, work, baseline):
    """Compare the two projection folds with command reuse and hand-written C#."""
    return collect_probe(source, sdk, work, baseline, "fold-cross")


def summarize_fold_cross(folder, source, baseline):
    """Report the two independent series and pool their within-round comparisons."""
    return repeated_crossover(folder, source, baseline, "fold-cross")


def collect_page_cross(source, sdk, work, baseline):
    """Rotate the original, decoder-only and folded page readers against C#."""
    return collect_probe(source, sdk, work, baseline, "page-cross")


def summarize_page_cross(folder, source, baseline):
    """Compare both changes and the combined effect under identical pooling."""
    return repeated_crossover(folder, source, baseline, "page-cross")


def collect_decode_cross(source, sdk, work, baseline):
    """Interleave the decoder revision with the previous pooled readers."""
    return collect_probe(source, sdk, work, baseline, "decode-cross")


def summarize_decode_cross(folder, source, baseline):
    """Verify the decoder crossover and compare pooled latency within each round."""
    return repeated_crossover(folder, source, baseline, "decode-cross")


def collect_pool_read(source, sdk, work, baseline):
    """Measure the command lifecycle on pooled and retained connections."""
    return collect_probe(source, sdk, work, baseline, "pool-read")


def collect_pool_cross(source, sdk, work, baseline):
    """Rotate pooled readers on one data source with normal resets."""
    return collect_probe(source, sdk, work, baseline, "pool-cross")


def summarize_pool_cross(folder, source, baseline):
    """Verify and compare ordinary readers against two published revisions."""
    return repeated_crossover(folder, source, baseline, "pool-cross")


def collect_text_pair(source, sdk, work, baseline):
    """Compare the two acquisition paths on a single retained SDK session."""
    return collect_probe(source, sdk, work, baseline, "text-pair")


def collect_text_read(source, sdk, work, baseline):
    """Measure per-field provider acquisition, extraction and release."""
    return collect_probe(source, sdk, work, baseline, "text-read")


def collect_text_cross(source, sdk, work, baseline):
    """Interleave the unmodified text reader and two pinned controls."""
    return collect_probe(source, sdk, work, baseline, "text-cross")


def summarize_text_cross(folder, source, baseline):
    """Compare text-reader revisions within the same process and round."""
    return repeated_crossover(folder, source, baseline, "text-cross")


def collect_row_loop(source, sdk, work, baseline):
    """Time retained row iteration and field admission on the selected SDK."""
    return collect_probe(source, sdk, work, baseline, "row-loop")


def collect_row_cross(source, sdk, work, baseline):
    """Compare the uninstrumented decoder with two earlier SDKs and C#."""
    return collect_probe(source, sdk, work, baseline, "row-cross")


def copies_command(revision):
    """The two pre-optimization builds have distinct slot-copy and descriptor sites."""
    return revision in COMMAND_CONTROLS.values()


def collect_command(source, sdk, work, baseline):
    """Measure command allocations and the four phases of each retained read."""
    return collect_probe(source, sdk, work, baseline, "command")


def collect_command_cross(source, sdk, work, baseline):
    """Rotate three unmodified SDK revisions against a retained C# reader."""
    return collect_probe(source, sdk, work, baseline, "command-cross")


def collect_crossover(source, sdk, work, baseline):
    """Compare the published adapters on the same provider without internal probes."""
    return collect_probe(source, sdk, work, baseline, "crossover")


def stage_adapters(source, sdk, work, client, revision, controls, sdk_patches=()):
    """Stage isolated Cohesive dependencies while requiring one shared Npgsql build."""
    builds = {}
    for label, commit in {**controls, "direct": revision}.items():
        binary = client
        if label in controls:
            export_sdk(sdk, commit, work / label / "sdk")
            for sdk_patch in sdk_patches:
                run("git", "apply", sdk_patch, cwd=work / label / "sdk")
            binary = build(source, work / label)
        if sha(binary.parent / "Npgsql.dll") != sha(client.parent / "Npgsql.dll"):
            raise ValueError("Provider builds differ")
        folder = client.parent / label
        folder.mkdir()
        for path in binary.parent.glob("Cohesive*.dll"):
            shutil.copy2(path, folder)
        builds[label] = {
            "sdk": commit,
            "adapter": sha(folder / "Cohesive.Adapters.Postgres.dll"),
        }
    return builds


def probe_patches(source, study, revision):
    """List each diagnostic input once, in client application order after any SDK patch."""
    folder = source.parent / study
    patches = {}
    if study in RETURN_STUDIES:
        patches["sessionPatch"] = source.parent / "page-session/profile.patch"
        if study != "return-alloc":
            patches["readerPatch"] = source.parent / "return-alloc/profile.patch"
        if study in RETURN_DIRECT:
            if study in RETURN_CROSSOVERS:
                patches["rotationPatch"] = source.parent / "return-cross/profile.patch"
            folder = source.parent / "return-direct"
        if study == "return-path":
            patches["sdkPatch"] = folder / "sdk.patch"
            if revision == "fe4ddf3423c0597e2cbb2f57b4215e942f9047bd":
                patches["textPatch"] = folder / "preview.patch"
    if study in ("page-cost", "page-finish", "page-fields", "page-wire", "page-tail"):
        patches["sdkPatch"] = source.parent / "page-cost/sdk.patch"
        patches["capturePatch"] = source.parent / "pagination/profile.patch"
        if study in ("page-finish", "page-fields", "page-wire", "page-tail"):
            patches["textPatch"] = folder / "sdk.patch"
            patches["costPatch"] = source.parent / "page-cost/profile.patch"
    if study == "page-tail":
        folder = source.parent / "page-wire"
    if study == "text-pair":
        patches["sdkPatch"] = source.parent / "text-read/optimized.patch"
        patches["textPatch"] = folder / "sdk.patch"
        patches["sessionPatch"] = source.parent / "page-session/profile.patch"
        patches["rowPatch"] = source.parent / "row-loop/profile.patch"
    if study == "text-read":
        if revision == CROSSOVER_CONTROLS["text-cross"]["inline"]:
            patches["sdkPatch"] = source.parent / "row-loop/sdk.patch"
            patches["textPatch"] = folder / "sdk.patch"
        else:
            patches["sdkPatch"] = folder / "optimized.patch"
        folder = source.parent / "row-loop"
    if study in ("decoder", "buffers", "integers", "row-loop", "pool-read"):
        patches["sdkPatch"] = folder / "sdk.patch"
    if study == "command":
        patches["sdkPatch"] = folder / (
            "sdk.patch" if copies_command(revision) else "bound.patch"
        )
    if study in (
        "buffers",
        "integers",
        "command",
        "row-loop",
        "text-read",
        "pool-read",
    ):
        patches["sessionPatch"] = source.parent / "page-session/profile.patch"
    if study in CROSSOVER_CONTROLS:
        patches["crossoverPatch"] = source.parent / "crossover/profile.patch"
    if study in SIZE_CONTROLS:
        folder = source.parent / "page-sizes"
    if study == "page-reader":
        patches["sdkPatch"] = folder / "sdk.patch"
        patches["sizePatch"] = source.parent / "page-sizes/profile.patch"
    if study in PROJECTION_PROBES:
        folder = source.parent / "page-project"
        patches["sdkPatch"] = folder / "sdk.patch"
        patches["labelsPatch"] = (
            source.parent / PROJECTION_PROBES[study] / "profile.patch"
        )
    if study in ROTATION_STUDIES:
        folder = source.parent / "page-tail/rotation"
        if study == "tail-phases":
            patches["sdkPatch"] = source.parent / "page-cost/sdk.patch"
            patches["textPatch"] = source.parent / "page-finish/sdk.patch"
    if study in COLLECTION_STUDIES:
        folder = source.parent / "page-tail"
        patches["labelsPatch"] = source.parent / "finish-cross/profile.patch"
    if study in WHOLE_PAGE:
        folder = source.parent / "finish-cross"
    if study in ROW_TIMINGS:
        folder = source.parent / "loop-pair"
        patches["sdkPatch"] = folder / "sdk.patch"
        patches["labelsPatch"] = source.parent / "finish-cross/profile.patch"
    if study in ("row-cross", "text-cross"):
        patches["retainedPatch"] = source.parent / "command-cross/profile.patch"
    patches["patch"] = folder / "profile.patch"
    if study == "tail-phases":
        patches["phasePatch"] = folder / "phases.patch"
    if study in PAGE_STUDIES:
        spec = PAGE_STUDIES[study]
        if spec.distinct:
            patches["distinctPatch"] = source.parent / "page-wire/distinct.patch"
        if spec.order_patch:
            patches["orderPatch"] = source.parent / spec.order_patch
    return patches


def probe_trials(study):
    """Use a second series for the noisy pooled tail comparison."""
    return (
        TRIALS + CONFIRMATION
        if study
        in (
            *ROTATION_STUDIES,
            "fold-cross",
            "finish-cross",
            "project-cross",
            *WHOLE_PAGE,
            *RETURN_CROSSOVERS,
        )
        else TRIALS
    )


def collect_probe(source, sdk, work, baseline, study):
    """Run a diagnostic against the exact revision and environment of a verified matrix."""
    replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    export_sdk(sdk, revision, work / "sdk")
    patches = probe_patches(source, study, revision)
    instrumentation = {key: sha(path) for key, path in patches.items()}
    sdk_patches = tuple(
        patches.pop(key) for key in ("sdkPatch", "textPatch") if key in patches
    )
    for sdk_patch in sdk_patches:
        run("git", "apply", sdk_patch, cwd=work / "sdk")
    client = build(source, work, patch=tuple(patches.values()))
    if study == "crossover" or study in CROSSOVER_CONTROLS:
        controls = CROSSOVER_CONTROLS.get(study, CONTROLS)
        instrumentation["builds"] = stage_adapters(
            source, sdk, work, client, revision, controls, sdk_patches
        )
    result = work / "results"
    if study in CROSSOVER_CONTROLS or study in (
        "row-loop",
        "text-read",
        "text-pair",
        "pool-read",
        "page-cost",
        "page-finish",
        "page-fields",
        "page-wire",
        "page-tail",
        *RETURN_STUDIES,
    ):
        result.mkdir()
        for trial in probe_trials(study):
            measure_probe(
                source,
                work / trial,
                result / trial,
                client,
                revision,
                instrumentation,
                study,
            )
    else:
        measure_probe(source, work, result, client, revision, instrumentation, study)
    return result


def rotation_index(study, trial):
    """Counterbalance SDK loading against process chronology on the second pass."""
    names = probe_trials(study)
    return (names[::-1] if study == "tail-reverse" else names).index(trial)


def measure_probe(source, work, result, client, revision, instrumentation, study):
    """Start fresh client and database processes with the already staged binaries."""
    work.mkdir(exist_ok=True)
    mode = PROBE_MODES[study]
    with (
        runner("direct", []) as linux,
        verification_run(work / "db", "page-profile", WrongResult) as database,
    ):
        trial = rotation_index(study, result.name) if study in ROTATION_STUDIES else 0
        record = execute(
            linux, database, client, str(trial), str(COUNT), str(ROUNDS), mode
        )
        record["postgresImage"] = database.image_id
        record["runtimes"] = capture(
            "docker", "exec", linux.name, "dotnet", "--list-runtimes"
        ).splitlines()
    result.mkdir()
    path = result / f"{mode}.json.gz"
    path.write_bytes(
        gzip.compress(json.dumps(record, separators=(",", ":")).encode(), mtime=0)
    )
    dump(
        result / "inputs.json",
        {
            "sdk": revision,
            **instrumentation,
            "sources": sources(source),
            "client": sha(client),
            "adapter": sha(client.parent / "Cohesive.Adapters.Postgres.dll"),
            "linux": IMAGE,
            "postgres": POSTGRES,
            "trial": sha(path),
        },
    )


def plan_summary(plans, labels=("csharp", "first", "last"), *, include_shape=False):
    """Extract actual scan cardinalities and sorts from every prepared EXPLAIN."""
    summary = {label: {} for label in labels}

    def nodes(node):
        """Walk subqueries so projection wrappers do not change plan attribution."""
        yield node
        for child in node.get("Plans", ()):
            yield from nodes(child)

    for item in plans:
        label, cursor = item["label"], item["cursor"]
        if (
            label not in summary
            or cursor not in CURSORS
            or str(cursor) in summary[label]
        ):
            raise ValueError("Invalid page plan identity")
        root = item["plan"]["Plan"]
        tree = list(nodes(root))
        scans = [node for node in tree if node.get("Relation Name") == "orders"]
        expected = min(8, 1024 - cursor)
        if (
            len(scans) != 1
            or root["Actual Rows"] != expected
            or scans[0]["Actual Loops"] != 1
        ):
            raise ValueError("Invalid page plan cardinality")
        scan = scans[0]
        summary[label][str(cursor)] = {
            "scan": scan["Node Type"],
            "index": scan.get("Index Name"),
            "rows": scan["Actual Rows"],
            "filtered": scan.get("Rows Removed by Filter", 0),
            "sort": any("Sort" in node["Node Type"] for node in tree),
        }
        if include_shape:
            summary[label][str(cursor)]["nodes"] = [
                {"operation": node["Node Type"], "width": node["Plan Width"]}
                for node in tree
            ]
    if any(len(group) != len(CURSORS) for group in summary.values()):
        raise ValueError("Incomplete page plans")
    return summary


def summarize(folder, source, baseline):
    """Verify pinned inputs, the one SQL difference, plan coverage and every timed batch."""
    data = read_probe(folder, source, baseline, "pagination")
    if data["frequency"] != 1_000_000_000:
        raise ValueError("Unexpected page clock")
    return report(data)


def summarize_scalars(folder, source, baseline):
    """Verify the allocation probe and compare the two acquisition methods."""
    return scalar_report(read_probe(folder, source, baseline, "scalars"))


def read_probe(folder, source, baseline, study):
    """Reject a mismatched archive before interpreting any experimental counters."""
    mode = PROBE_MODES[study]
    manifest = read_json(folder / "inputs.json")
    path = folder / f"{mode}.json.gz"
    patches = probe_patches(source, study, manifest["sdk"])
    # A diagnostic SDK build must never be counted as an uninstrumented run.
    if {key for key in manifest if key.lower().endswith("patch")} != set(patches):
        raise ValueError("Unexpected pagination probe patches")
    if (
        any(
            not re.fullmatch("[0-9a-f]{64}", manifest[key])
            for key in ("adapter", "client")
        )
        or manifest["trial"] != sha(path)
        or manifest["sdk"] != read_json(baseline / "inputs.json")["sdk"]
        or manifest["sources"] != sources(source)
        or any(manifest.get(key) != sha(diff) for key, diff in patches.items())
        or manifest["linux"] != IMAGE
        or manifest["postgres"] != POSTGRES
    ):
        raise ValueError("Unexpected pagination inputs")
    data = json.loads(gzip.decompress(path.read_bytes()))
    runtime = replay(baseline, source)["runtime"]
    key, schedule = "cursors", CURSORS
    if study in (*SIZE_CONTROLS, "page-reader"):
        schedule = [1023]
    elif study in COLLECTION_STUDIES:
        key, schedule = "workloads", COLLECTION_STUDIES[study]
    if (
        data["count"] != COUNT
        or data["rounds"] != ROUNDS
        or data.get(key) != schedule
        or data["version"] != "17.10"
        or data["postgresImage"] != runtime["postgres"]
        or data["runtimes"] != runtime["dotnet"]
    ):
        raise ValueError("Unexpected page workload")
    return data


DECODERS = ("Copy", "Reuse", "NoLength", "OneCount", "Both", "Direct", "Csharp")


def summarize_command_cross(folder, source, baseline):
    """Compare the command change with its two control builds."""
    return repeated_crossover(folder, source, baseline, "command-cross")


def summarize_row_cross(folder, source, baseline):
    """Compare the decoder change with its two control builds."""
    return repeated_crossover(folder, source, baseline, "row-cross")


def repeated_probe(folder, names=TRIALS):
    """Require identical builds and independent captures before combining rounds."""
    binaries = []
    captures = set()
    for trial in names:
        inputs = read_json(folder / trial / "inputs.json")
        binaries.append((inputs["client"], inputs["adapter"], inputs.get("builds")))
        captures.add(inputs["trial"])
    if len(captures) != len(names) or any(pair != binaries[0] for pair in binaries):
        raise ValueError("Expected independent trials with identical probe binaries")
    return {trial: folder / trial for trial in names}


def repeated_crossover(folder, source, baseline, study):
    """Check each loaded adapter before pooling the paired rounds."""
    controls = CROSSOVER_CONTROLS[study]
    trials = {
        name: crossover_batches(path, source, baseline, study, controls)
        for name, path in repeated_probe(folder, probe_trials(study)).items()
    }

    if study in COLLECTION_STUDIES:
        return compare_groups(trials, controls, COLLECTION_STUDIES[study])
    report = crossover_summary(trials, controls)
    if study in PAGE_STUDIES and PAGE_STUDIES[study].by_size:
        sizes = [min(8, 1024 - cursor) for cursor in CURSORS]
        report["byRows"] = compare_groups(trials, controls, sizes)
    return report


def compare_groups(trials, controls, schedule):
    """Group verified calls by workload before computing each round's percentiles."""
    result = {}
    for group in sorted(set(schedule)):
        # The two full-page cursors contribute to the same round. Keep each
        # arm's samples in the original order and never pool different rounds.
        indices = [i for i, label in enumerate(schedule * COUNT) if label == group]
        batches = {
            arm: [
                [ticks[i] for i in indices]
                for trial in trials.values()
                for ticks in trial[arm]
            ]
            for arm in (*controls, "direct", "csharp")
        }
        result[str(group)] = compare_crossover(batches, controls)
    return result


def crossover_summary(trials, controls):
    """Pool verified rotations and expose independent confirmation when collected."""

    def aggregate(names):
        """Keep raw rounds equally weighted across selected processes."""
        combined = {
            label: [batch for name in names for batch in trials[name][label]]
            for label in trials[TRIALS[0]]
        }
        return compare_crossover(combined, controls)

    result = {
        "trials": {
            trial: compare_crossover(groups, controls)
            for trial, groups in trials.items()
        },
        "combined": aggregate(trials),
    }
    if len(trials) > len(TRIALS):
        result["initial"] = aggregate(TRIALS)
        result["repeat"] = aggregate(CONFIRMATION)
    return result


def summarize_crossover(folder, source, baseline):
    """Compare the original decoder crossover using its registered controls."""
    batches = crossover_batches(folder, source, baseline, "crossover", CONTROLS)
    return compare_crossover(batches, CONTROLS)


def crossover_observations(folder, source, baseline, study, controls):
    """Return timed rows from a verified SDK comparison."""
    return crossover_record(folder, source, baseline, study, controls)["observations"]


def crossover_record(folder, source, baseline, study, controls):
    """Verify the loaded adapters against their staged binaries before comparing timings."""
    data = read_probe(folder, source, baseline, study)
    inputs = read_json(folder / "inputs.json")
    if (
        data["frequency"] != 1_000_000_000
        or set(data["adapters"]) != {*controls, "direct"}
        or len(set(data["adapters"].values())) != len(controls) + 1
        or data["adapters"].get("direct") != inputs["adapter"]
        or inputs["builds"]
        != {
            name: {"sdk": revision, "adapter": data["adapters"][name]}
            for name, revision in {**controls, "direct": inputs["sdk"]}.items()
        }
        or any(
            not re.fullmatch("[0-9a-f]{64}", digest)
            for digest in data["adapters"].values()
        )
    ):
        raise ValueError("Unexpected crossover builds")
    return data


TEXT_WIDTHS = (128, 129, 1024, 4096, 8192, 8193, 16384, 65527)
TEXT_ARMS = ("merged", "direct", "csharp")


def size_batches(observations, arms=TEXT_ARMS):
    """Check every size, encoding and rotating block before pairing process deltas."""
    groups = {}
    expected = (
        (width, alphabet, r, arms[(r + 3 + position) % len(arms)])
        for width in TEXT_WIDTHS
        for alphabet in ("ascii", "multibyte")
        for r in range(ROUNDS)
        for position in range(len(arms))
    )
    for case, row in zip(expected, observations, strict=True):
        width, alphabet, _, arm = case
        if (
            (row["width"], row["alphabet"], row["round"], row["arm"]) != case
            or any(
                type(row[key]) is not int
                for key in ("width", "round", "allocated", "elapsed")
            )
            or min(row["allocated"], row["elapsed"]) <= 0
        ):
            raise ValueError("Invalid text allocation block")
        groups.setdefault(f"{alphabet}-{width}", {}).setdefault(arm, []).append(row)
    return groups


def reader_batches(observations):
    """Validate constructor counts and deltas against the known single-row fixture."""
    groups = size_batches(observations, ("direct", "csharp"))
    for row in observations:
        expected = COUNT if row["arm"] == "direct" and row["width"] > 8192 else 0
        amount = row["constructorBytes"]
        if (
            type(row["opens"]) is not int
            or row["opens"] != expected
            or type(amount) is not int
            or not 0 <= amount <= row["allocated"]
            or bool(amount) != bool(expected)
        ):
            raise ValueError("Invalid stream reader allocation")
    return groups


def reader_report(trials):
    """Separate measured constructor bytes from the paired whole-page difference."""
    report = {}
    for case in trials[0]:
        direct = [row for trial in trials for row in trial[case]["direct"]]
        csharp = [row for trial in trials for row in trial[case]["csharp"]]
        report[case] = {
            "pagesPerArm": len(direct) * COUNT,
            "opens": sum(row["opens"] for row in direct),
            "constructorBytesPerPage": median(row["constructorBytes"] for row in direct)
            / COUNT,
            "extraBytesPerPage": median(
                a["allocated"] - b["allocated"]
                for a, b in zip(direct, csharp, strict=True)
            )
            / COUNT,
        }
    return report


def summarize_reader(folder, source, baseline):
    """Replay pinned direct-reader construction probes for each independent process."""
    trials = {}
    study = "page-reader"
    for name, path in repeated_probe(folder).items():
        rows = crossover_observations(
            path, source, baseline, study, CROSSOVER_CONTROLS[study]
        )
        trials[name] = reader_batches(rows)
    return {
        "trials": {name: reader_report([groups]) for name, groups in trials.items()},
        "combined": reader_report(list(trials.values())),
    }


def size_report(trials):
    """Report medians per page and paired block ratios for each payload separately."""
    result = {}
    for case in trials[0]:
        result[case] = {}
        for metric, field, scale in (
            ("bytes", "allocated", 1),
            ("meanUs", "elapsed", 1000),
        ):
            values = {
                arm: [
                    row[field] / COUNT / scale
                    for trial in trials
                    for row in trial[case][arm]
                ]
                for arm in TEXT_ARMS
            }
            result[case][metric] = {
                **{arm: median(blocks) for arm, blocks in values.items()},
                "vsMerged": compare(values["direct"], values["merged"]),
                "vsCsharp": compare(values["direct"], values["csharp"]),
            }
    return result


def summarize_sizes(folder, source, baseline, *, study="page-sizes"):
    """Validate the isolated SDK binaries and recompute the one-row payload sweep."""
    trials = {}
    for name, path in repeated_probe(folder).items():
        rows = crossover_observations(
            path, source, baseline, study, CROSSOVER_CONTROLS[study]
        )
        trials[name] = size_batches(rows)
    return {
        "trials": {name: size_report([groups]) for name, groups in trials.items()},
        "combined": size_report(list(trials.values())),
    }


def crossover_batches(folder, source, baseline, study, controls):
    """Check adapter identity and the full rotation before pairing elapsed times."""
    observations = crossover_observations(folder, source, baseline, study, controls)
    schedule = COLLECTION_STUDIES.get(study, CURSORS)
    return checked_crossover(
        observations, controls, row_loop=study in ROW_TIMINGS, schedule=schedule
    )


def checked_crossover(
    observations, controls, *, row_loop=False, candidate="direct", schedule=CURSORS
):
    """Reject partial or reordered batches before combining independent trials."""
    labels = (*controls, candidate, "csharp")
    expected = ((r, label) for r in range(3 * ROUNDS) for label in labels)
    batches = {label: [] for label in labels}
    for (r, label), row in zip(expected, observations, strict=True):
        ticks = row["ticks"]
        if (
            type(row["round"]) is not int
            or row["round"] != r
            or row["arm"] != label
            or len(ticks) != COUNT * len(schedule)
            or any(type(v) is not int or v < 0 for v in ticks)
            # Only an empty page can finish its loop within a single tick.
            or any(
                v == 0 and (not row_loop or schedule[i % len(schedule)] != 1024)
                for i, v in enumerate(ticks)
            )
        ):
            raise ValueError("Invalid crossover batch")
        batches[label].append(ticks)
    return batches


def compare_crossover(batches, controls):
    """Compute each latency percentile within a round, then pair readers in that round."""
    results = {}
    for key, statistic in (("p50Us", median), ("p99Us", percentile)):
        samples = {
            label: [statistic(batch) / 1000 for batch in rounds]
            for label, rounds in batches.items()
        }
        results[key] = {
            label: {
                "median": median(values),
                "vsCsharp": compare(values, samples["csharp"]),
                **{
                    "vs" + name.title(): compare(values, samples[name])
                    for name in reversed(controls)
                },
            }
            for label, values in samples.items()
            if label != "csharp"
        }
        results[key]["csharp"] = {"median": median(samples["csharp"])}
    return results


COST_ARMS = ("sdk", "generated", "flat", "csharp")
COST_PHASES = ("Setup", "Execute", "Finish")
FINISH_PHASES = ("Rows", "Close", "Release", "Project")
PROJECT_PHASES = ("Validate", "Build", "Clear", "Return")


def projection_batches(observations, controls):
    """Require exactly one complete projection per SDK call inside its wall time."""
    checked_crossover(observations, controls)
    groups = {arm: [] for arm in (*controls, "direct")}
    for batch in observations:
        samples = batch["stages"]
        arm = batch["arm"]
        if arm == "csharp":
            if samples is not None:
                raise ValueError("Unexpected projection on C# baseline")
            continue
        if not isinstance(samples, list) or len(samples) != len(batch["ticks"]):
            raise ValueError("Missing projection samples")
        for sample, elapsed in zip(samples, batch["ticks"], strict=True):
            if (
                not isinstance(sample, dict)
                or sample.keys() != set(PROJECT_PHASES)
                or any(type(t) is not int or t < 0 for t in sample.values())
                or not 0 < sum(sample.values()) <= elapsed
            ):
                raise ValueError("Invalid projection markers")
        groups[arm].append(samples)
    return groups


def phase_statistics(groups, phase):
    """Sum each call before computing per-reader, per-round percentiles in µs."""
    durations = {
        arm: [
            [sum(s.values()) if phase == "Total" else s[phase] for s in batch]
            for batch in batches
        ]
        for arm, batches in groups.items()
    }
    metrics = {
        metric: {
            arm: [stat(batch) / 1000 for batch in batches]
            for arm, batches in durations.items()
        }
        for metric, stat in (("p50Us", median), ("p99Us", percentile))
    }
    return durations, metrics


def projection_report(groups):
    """Measure individual stages and the sum for each call before pairing rounds."""
    report = {
        "tail": {
            arm: slow_pages(batches, PROJECT_PHASES) for arm, batches in groups.items()
        }
    }
    for phase in (*PROJECT_PHASES, "Total"):
        durations, metrics = phase_statistics(groups, phase)
        if phase == "Build" and "inline" in groups:
            # Cursor 1024 constructs an empty array, with no per-row delegate calls.
            report["constructionByCursor"] = by_cursor(durations, "direct", "inline")
        # Supplement the percentiles for phases that last only a few clock ticks.
        metrics["meanUs"] = {
            arm: [mean(batch) / 1000 for batch in batches]
            for arm, batches in durations.items()
        }
        report[phase] = {}
        for metric, values in metrics.items():
            report[phase][metric] = {
                "median": {arm: median(times) for arm, times in values.items()},
                # A sub-tick phase cannot serve as a ratio denominator.
                "directVs": {
                    arm: compare(values["direct"], times) if all(times) else None
                    for arm, times in values.items()
                    if arm != "direct"
                },
            }
    return report


def summarize_projection(folder, source, baseline, study):
    """Verify each process and summarize all paired rounds at equal weight."""
    controls = CROSSOVER_CONTROLS[study]
    groups = {arm: [] for arm in (*controls, "direct")}
    trials = {}
    for name, path in repeated_probe(folder).items():
        rows = crossover_observations(path, source, baseline, study, controls)
        batches = projection_batches(rows, controls)
        trials[name] = projection_report(batches)
        for arm, samples in batches.items():
            groups[arm].extend(samples)
    return {"trials": trials, "combined": projection_report(groups)}


FIELD_COUNTERS = (
    "Id",
    "Number",
    "Tenant",
    "IdBytes",
    "NumberBytes",
    "TenantBytes",
    "Pending",
    "Shared",
)


ID_STAGES = ("Position", "Prepare", "Transfer", "Decode")
WIRE_TIMES = ("Setup", "Execute", *ID_STAGES, "Getter", "Other")
WIRE_COUNTERS = (*WIRE_TIMES, "Pending")


def valid_cost_sample(sample, phases, page, label):
    """Validate clocks and bound counters by the independent cursor schedule."""
    if (
        not isinstance(sample, dict)
        or sample.keys() != set(phases)
        or any(type(value) is not int or value < 0 for value in sample.values())
    ):
        return False
    rows = min(8, 1024 - CURSORS[page % len(CURSORS)])
    if phases == WIRE_COUNTERS:
        # Empty pages have no ID. Only the SDK uses the bounded stream.
        if not sample["Execute"] or sample["Pending"] > rows:
            return False
        bounded = sum(sample[key] for key in ID_STAGES)
        if not rows:
            return not (bounded or sample["Getter"])
        if label == "sdk":
            return not sample["Getter"]
        return not (bounded or sample["Pending"])
    if phases == FIELD_COUNTERS:
        if rows == 0:
            return not any(sample.values())
        return sample["Pending"] <= 3 * rows and sample["Shared"] < rows
    # The empty-page row loop can take less than one clock tick.
    return (
        sum(sample.values()) > 0 if phases == FINISH_PHASES else sample["Execute"] > 0
    )


def cost_batches(data, phases=COST_PHASES):
    """Require identical SQL for the generated replay and every call in the rotation."""
    statements = data["statements"]
    if (
        data["frequency"] != 1_000_000_000
        or set(statements) != set(COST_ARMS)
        or any(not isinstance(sql, str) or not sql for sql in statements.values())
        or statements["sdk"] != statements["generated"]
        or len(set(statements.values())) != 3
    ):
        raise ValueError("Unexpected page replay statements or clock")
    groups = {label: [] for label in COST_ARMS}
    order = ((r, label) for r in range(3 * ROUNDS) for label in COST_ARMS)
    for (r, label), batch in zip(order, data["observations"], strict=True):
        samples = batch["samples"]
        if (
            type(batch["round"]) is not int
            or batch["round"] != r
            or batch["label"] != label
            or len(samples) != COUNT * len(CURSORS)
            or any(
                not valid_cost_sample(sample, phases, page, label)
                for page, sample in enumerate(samples)
            )
        ):
            raise ValueError("Invalid page cost batch")
        groups[label].append(samples)
    return groups


def slow_pages(batches, phases=COST_PHASES):
    """Select the same calls for every stage from each round's whole-page tail."""
    tail = []
    for batch in batches:
        # A diagnostic can also record counts. Only durations rank slow calls.
        totals = [sum(sample[key] for key in phases) for sample in batch]
        cutoff = percentile(totals)
        tail.extend(
            sample
            for sample, total in zip(batch, totals, strict=True)
            if total >= cutoff
        )
    return {
        "calls": len(tail),
        "meanUs": {
            name: mean(sample[name] for sample in tail) / 1000 for name in phases
        },
    }


def cost_report(groups, phases=COST_PHASES):
    """Compute whole-call and stage distributions separately, pairing within rounds."""

    def delta(left, right):
        """Compare signed microsecond differences within matched rounds."""
        return median(x - y for x, y in zip(left, right, strict=True))

    report = {}
    report["tail"] = {
        arm: slow_pages(batches, phases) for arm, batches in groups.items()
    }
    for phase in (*phases, "Total"):
        durations, metrics = phase_statistics(groups, phase)
        report[phase] = {}
        if phase == "Rows":
            # The empty page separates fixed reader work from per-row decoding.
            report[phase]["byCursor"] = by_cursor(durations, "sdk", "csharp")
        for metric, values in metrics.items():
            # The C# release interval contains just adjacent clock reads.
            positive = all(v > 0 for v in values["csharp"])
            if not positive and phase != "Release":
                raise ValueError("Missing positive C# phase baseline")
            report[phase][metric] = {
                **{arm: median(v) for arm, v in values.items()},
                "sdkMinusGenerated": delta(values["sdk"], values["generated"]),
                "generatedMinusFlat": delta(values["generated"], values["flat"]),
                "sdkMinusCsharp": delta(values["sdk"], values["csharp"]),
                "sdkVsCsharp": compare(values["sdk"], values["csharp"])
                if phase != "Release"
                else None,
            }
    return report


def summarize_page_cost(folder, source, baseline):
    """Rebuild whole-page timings for the original three-stage profile."""
    return summarize_cost(folder, source, baseline, "page-cost", COST_PHASES)


def summarize_finish(folder, source, baseline):
    """Rebuild post-execution timings, excluding command setup and execution."""
    return summarize_cost(folder, source, baseline, "page-finish", FINISH_PHASES)


def field_report(groups, phases):
    """Normalize per-round counters by returned rows, keeping suspensions explicit."""
    rows = COUNT * sum(min(8, 1024 - cursor) for cursor in CURSORS)
    report = {}
    for arm, batches in groups.items():
        totals = {
            k: [sum(sample[k] for sample in batch) for batch in batches] for k in phases
        }
        report[arm] = {
            "rows": rows * len(batches),
            "pending": sum(totals["Pending"]),
            "shared": sum(totals["Shared"]),
            "nsPerRow": {
                key: median(totals[key]) / rows for key in ("Id", "Number", "Tenant")
            },
            "syncBytesPerRow": {
                key: median(totals[key + "Bytes"]) / rows
                for key in ("Id", "Number", "Tenant")
            },
        }
    return report


def wire_report(groups, _phases):
    """Break out distinct IDs and follow the same slow calls across all stages."""
    rows = COUNT * sum(min(8, 1024 - cursor) for cursor in CURSORS)
    result = {}
    for label, batches in groups.items():
        keys = ID_STAGES if label == "sdk" else ("Getter",)
        per_row = {
            key: median(sum(sample[key] for sample in batch) for batch in batches)
            / rows
            for key in keys
        }
        # A single field may be below clock resolution. A whole study cannot be.
        if min(per_row.values()) <= 0:
            raise ValueError("Missing ID timing markers")
        result[label] = {
            "rows": rows * len(batches),
            "pending": sum(sample["Pending"] for batch in batches for sample in batch),
            "nsPerRow": per_row,
            "tail": slow_pages(batches, WIRE_TIMES),
        }
    return result


def summarize_cost(folder, source, baseline, study, phases):
    """Verify the three probes and their prepared execution plans before aggregation."""
    report = {FIELD_COUNTERS: field_report, WIRE_COUNTERS: wire_report}.get(
        phases, cost_report
    )
    groups = {label: [] for label in COST_ARMS}
    trials = {}
    statements = None
    for name, path in repeated_probe(folder).items():
        data = read_probe(path, source, baseline, study)
        batches = cost_batches(data, phases)
        if statements is not None and data["statements"] != statements:
            raise ValueError("Page SQL changed across trials")
        statements = data["statements"]
        trials[name] = {
            "plans": plan_summary(
                data["plans"], ("csharp", "generated", "flat"), include_shape=True
            ),
            "cost": report(batches, phases),
        }
        for arm, rows in batches.items():
            groups[arm].extend(rows)
    return {
        "trials": trials,
        "combined": report(groups, phases),
        "statements": statements,
    }


def summarize_decoder(folder, source, baseline):
    """Verify one serial, rotated page study and compare costs within each round."""
    data = read_probe(folder, source, baseline, "decoder")
    if data["frequency"] != 1_000_000_000:
        raise ValueError("Unexpected decoder clock")
    return decoder_report(data["observations"])


def decoder_report(observations):
    """Check every page and nonoverlapping timing window before computing ratios."""
    groups = {arm: [[] for _ in range(ROUNDS)] for arm in DECODERS}
    expected = (
        (r, page, DECODERS[(offset + page + r) % len(DECODERS)])
        for r in range(ROUNDS)
        for page in range(COUNT * len(CURSORS))
        for offset in range(len(DECODERS))
    )
    for (r, page, arm), row in zip(expected, observations, strict=True):
        if (
            row["round"] != r
            or row["page"] != page
            or row["arm"] != arm
            or any(
                type(row[k]) is not int
                for k in ("round", "page", "execute", "decode", "total")
            )
            or row["execute"] <= 0
            or row["decode"] < 0
            or (row["decode"] == 0) != (CURSORS[page % len(CURSORS)] == 1024)
            or row["execute"] + row["decode"] > row["total"]
        ):
            raise ValueError("Invalid decoder sample")
        groups[arm][r].append(row)

    def metrics(batch):
        """Separate command waits and decoding on the same calls in the slowest percentile."""
        total = [row["total"] for row in batch]
        p99 = percentile(total)
        tail = [row for row in batch if row["total"] >= p99]
        full = [
            row["decode"]
            for row in batch
            if CURSORS[row["page"] % len(CURSORS)] in (0, 512)
        ]
        return {
            "p50Us": median(total) / 1000,
            "p99Us": p99 / 1000,
            "executeP50Us": median(row["execute"] for row in batch) / 1000,
            "executeP99Us": percentile([row["execute"] for row in batch]) / 1000,
            "outsideExecuteP50Us": median(
                row["total"] - row["execute"] for row in batch
            )
            / 1000,
            "outsideExecuteP99Us": percentile(
                [row["total"] - row["execute"] for row in batch]
            )
            / 1000,
            "fullDecodeP50Us": median(full) / 1000,
            "fullDecodeP99Us": percentile(full) / 1000,
            "tailExecuteShare": median(row["execute"] / row["total"] for row in tail),
        }

    batches = {
        arm: [metrics(batch) for batch in rounds] for arm, rounds in groups.items()
    }
    result = {}
    for arm, rounds in batches.items():
        result[arm] = {}
        for key in rounds[0]:
            values = [row[key] for row in rounds]
            result[arm][key] = {
                "median": median(values),
                "vsReuse": compare(values, [row[key] for row in batches["Reuse"]]),
            }
    return result


def scalar_report(data):
    """Compare synchronous allocation windows around Npgsql calls and row buffering."""
    expected = ((r, bool((r + i) % 2)) for r in range(ROUNDS) for i in range(2))
    rows_per_batch = sum(min(8, 1024 - CURSORS[i % len(CURSORS)]) for i in range(COUNT))
    counters = (
        "textOpen",
        "textCopy",
        "numberRead",
        "boxes",
        "arrays",
        "collection",
        "allocated",
    )
    groups = {"task": [], "positioned": []}
    for (r, positioned), row in zip(expected, data["observations"], strict=True):
        if (
            type(row["round"]) is not int
            or type(row["rows"]) is not int
            or row["round"] != r
            or row["positioned"] is not positioned
            or row["rows"] != rows_per_batch
            or type(row["pending"]) is not int
            or not 0 <= row["pending"] <= 2 * rows_per_batch
            or (positioned and row["pending"] != 0)
            or any(type(row[field]) is not int or row[field] < 0 for field in counters)
            or row["allocated"] <= 0
            or sum(row[field] for field in counters if field != "allocated")
            > row["allocated"]
        ):
            raise ValueError("Invalid provider allocation batch")
        groups["positioned" if positioned else "task"].append(row)

    def values(label, field):
        """Return bytes per call in original paired round order."""
        return [row[field] / COUNT for row in groups[label]]

    differences = [
        a - b
        for a, b in zip(
            values("task", "textOpen"), values("positioned", "textOpen"), strict=True
        )
    ]
    return {
        "bytesPerPage": {
            key: {field: median(values(key, field)) for field in counters}
            for key in groups
        },
        "savedAtOpen": median(differences),
        "savedPerTextField": median(differences) * COUNT / (2 * rows_per_batch),
        "pending": sum(row["pending"] for row in groups["task"]),
        "processBytes": compare(
            values("positioned", "allocated"), values("task", "allocated")
        ),
    }


def report(data):
    """Compare the two SQL replays by cursor and separate them from end-to-end timings."""
    sql = data["statements"]
    if (
        sql["first"] == sql["last"]
        or sql["first"].replace("ASC NULLS FIRST", "ASC NULLS LAST") != sql["last"]
        or sql["sdk"] not in (sql["first"], sql["last"])
    ):
        raise ValueError("Expected only a change in physical null placement")
    labels = ("csharp", "sdk", "first", "last")
    expected = (
        (r, labels[(r + i) % len(labels)])
        for r in range(ROUNDS)
        for i in range(len(labels))
    )
    batches = {label: [] for label in labels}
    for (r, label), row in zip(expected, data["observations"], strict=True):
        ticks = row["ticks"]
        if (
            row["round"] != r
            or row["label"] != label
            or row["allocated"] <= 0
            or len(ticks) != COUNT
            or any(type(t) is not int or t <= 0 for t in ticks)
        ):
            raise ValueError("Invalid page batch")
        batches[label].append(ticks)
    return {
        "sdkOrder": "first" if sql["sdk"] == sql["first"] else "last",
        "plans": plan_summary(data["plans"]),
        "byCursor": by_cursor(batches, "last", "first"),
    }


def native_pages(folder):
    """Split a verified matrix by the one-based cursor rotation in Program.cs."""
    batches = {"sdk": [], "csharp": []}
    for trial in read_trials(folder).values():
        for row in trial["observations"]:
            if row["name"] == "page":
                batches[row["reader"]].append(row["ticks"])
    return by_cursor(batches, "sdk", "csharp")


def by_cursor(batches, candidate, control):
    """Compare like-sized pages using within-round ratios for each cursor."""
    metrics = {}
    for index, cursor in enumerate(CURSORS):
        values = {
            name: [median(ticks[index :: len(CURSORS)]) / 1000 for ticks in rows]
            for name, rows in batches.items()
        }
        metrics[str(cursor)] = {
            "p50Us": {name: median(times) for name, times in values.items()},
            # An empty-page loop may finish within one timer tick.
            f"{candidate}Vs{control.title()}": compare(
                values[candidate], values[control]
            )
            if all(values[control])
            else None,
        }
    return metrics
