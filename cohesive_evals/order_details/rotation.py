"""Replay balanced PostgreSQL page timings with a duplicate merged reader."""

from itertools import permutations
from statistics import median

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.order_details import pagination as pages
from cohesive_evals.order_details.load import build_output, percentile
from cohesive_evals.paired import compare

ARMS = ("pooled", "clone", "direct", "csharp")
ORDERS = [list(order) + [3] for order in permutations(range(3))]
SAMPLES = pages.COUNT * len(pages.CURSORS)


def collect_reverse(source, original, work, baseline):
    """Reuse the first pass's binaries and run its six load orders in reverse time order."""
    study = "tail-reverse"
    archive = original / "results"
    client = build_output(original / source.name)
    inputs = read_json(archive / "first/inputs.json")
    controls = pages.CROSSOVER_CONTROLS[study]
    for index, path in enumerate(
        pages.repeated_probe(archive, pages.probe_trials(study)).values()
    ):
        data = pages.crossover_record(path, source, baseline, "tail-rotation", controls)
        checked_rotation(data, index)
    if sha(client) != inputs["client"] or any(
        sha(client.parent / name / "Cohesive.Adapters.Postgres.dll") != build["adapter"]
        for name, build in inputs["builds"].items()
    ):
        raise ValueError("Rotation binaries changed before confirmation")
    patches = pages.probe_patches(source, study, inputs["sdk"])
    instrumentation = {key: sha(path) for key, path in patches.items()}
    instrumentation["builds"] = inputs["builds"]
    result = work / "results"
    result.mkdir()
    for trial in pages.probe_trials(study):
        pages.measure_probe(
            source,
            work / trial,
            result / trial,
            client,
            inputs["sdk"],
            instrumentation,
            study,
        )
    return result


def checked_rotation(record, trial_index, *, instrumented=False):
    """Reject changed loader order, control identity, missing cycles or invalid durations."""
    if (
        record["names"] != list(ARMS)
        or record["orders"] != ORDERS
        or record["loadOrder"] != ORDERS[trial_index][:-1]
        or record["cloneHash"] != record["adapters"]["pooled"]
    ):
        raise ValueError("Unexpected rotation identities")
    blocks = []
    expected = (
        (block, (part + block + trial_index) % len(ORDERS))
        for block in range(pages.ROUNDS if instrumented else 3 * pages.ROUNDS)
        for part in range(len(ORDERS))
    )
    for (block, cycle), row in zip(expected, record["observations"], strict=True):
        if (
            ("phases" in row) != instrumented
            or type(row["block"]) is not int
            or type(row["cycle"]) is not int
            or (row["block"], row["cycle"]) != (block, cycle)
            or len(row["ticks"]) != len(ARMS)
            or any(
                len(samples) != SAMPLES
                or any(type(t) is not int or t <= 0 for t in samples)
                for samples in row["ticks"]
            )
        ):
            raise ValueError("Invalid balanced rotation")
        if len(blocks) == block:
            blocks.append({})
        blocks[block][cycle] = dict(zip(ARMS, row["ticks"], strict=True))
    return blocks


def intervals(blocks, *, cycle=None, rows=None):
    """Select the same orders and result sizes in each arm of a given block."""
    selected = range(len(ORDERS)) if cycle is None else [cycle]
    result = {name: [] for name in ARMS}
    indices = None
    if rows is not None:
        indices = [
            i
            for i, cursor in enumerate(pages.CURSORS * pages.COUNT)
            if min(8, 1024 - cursor) == rows
        ]
    for block in blocks:
        for name in ARMS:
            values = []
            for key in selected:
                sample = block[key][name]
                values.extend(
                    sample if indices is None else (sample[i] for i in indices)
                )
            result[name].append(values)
    return result


def metrics(batches):
    """Compare like-sized block percentiles and show the identical-reader difference."""
    report = {}
    for label, statistic in (("p50Us", median), ("p99Us", percentile)):
        samples = {
            arm: [statistic(block) / 1000 for block in values]
            for arm, values in batches.items()
        }
        # Averaging the two control quantiles keeps sample counts per quantile equal.
        reference = [
            (a + b) / 2
            for a, b in zip(samples["pooled"], samples["clone"], strict=True)
        ]
        report[label] = {
            "median": {arm: median(values) for arm, values in samples.items()},
            "vsControls": compare(samples["direct"], reference),
            "vsPooled": compare(samples["direct"], samples["pooled"]),
            "vsClone": compare(samples["direct"], samples["clone"]),
            "cloneVsPooled": compare(samples["clone"], samples["pooled"]),
        }
        if "csharp" in samples:
            report[label]["vsCsharp"] = compare(samples["direct"], samples["csharp"])
    return report


PHASES = ("setup", "execute", "rows", "finish")


def checked_phases(record):
    """Verify SDK clocks tile every wall interval and preserve whole-call pairing."""
    for row in record["observations"]:
        clocks = row["phases"]
        if len(clocks) != len(ARMS) - 1:
            raise ValueError("Missing SDK clock")
        for clock, wall in zip(clocks, row["ticks"][:-1], strict=True):
            if set(clock) != set(PHASES):
                raise ValueError("Changed phase names")
            for total, *parts in zip(
                wall, *(clock[key] for key in PHASES), strict=True
            ):
                if any(
                    type(value) is not int or value < 0 for value in parts
                ) or total != sum(parts):
                    raise ValueError("Invalid clock intervals")
            if min(clock["execute"]) <= 0:
                raise ValueError("Missing execution time")


def phase_samples(record):
    """Group instrumented calls by block without sorting phases independently."""
    checked_phases(record)
    grouped = {arm: [] for arm in ARMS[:-1]}
    for row in record["observations"]:
        for name, clock in zip(grouped, row["phases"], strict=True):
            arm = grouped[name]
            if row["block"] == len(arm):
                arm.append([])
            arm[-1].extend(
                dict(zip(PHASES, values, strict=True))
                for values in zip(*(clock[key] for key in PHASES), strict=True)
            )
    return grouped


def phase_report(samples):
    """Measure each phase and the sum outside execution on matched SDK calls."""
    result = {
        "tail": {
            arm: pages.slow_pages(blocks, PHASES) for arm, blocks in samples.items()
        }
    }
    for key in (*PHASES, "outsideExecute"):
        durations = {
            arm: [
                [
                    sum(row.values()) - row["execute"]
                    if key == "outsideExecute"
                    else row[key]
                    for row in block
                ]
                for block in blocks
            ]
            for arm, blocks in samples.items()
        }
        result[key] = metrics(durations)
    return result


def original_batches(blocks):
    """Match the earlier 512-call statistic without mixing orders inside a quantile."""
    comparisons = {
        name: [block[cycle][name] for block in blocks for cycle in range(len(ORDERS))]
        for name in ARMS
    }
    return metrics(comparisons)


def summarize(folder, source, baseline, *, study="tail-rotation"):
    """Verify the matrix pins and compare each fresh process and the pooled blocks."""
    controls = pages.CROSSOVER_CONTROLS[study]
    paths = pages.repeated_probe(folder, pages.probe_trials(study))
    trials = {}
    per_order = {}
    blocks = []
    instrumented = study == "tail-phases"
    phases = {arm: [] for arm in ARMS[:-1]}
    for name, path in paths.items():
        index = pages.rotation_index(study, name)
        data = pages.crossover_record(path, source, baseline, study, controls)
        trial = checked_rotation(data, index, instrumented=instrumented)
        trials[name] = metrics(intervals(trial))
        # Preserve 36 rounds per process and ordering for the original-size
        # negative control. The six orderings share a process.
        per_order[name] = {
            "-".join(ARMS[i] for i in order): metrics(intervals(trial, cycle=cycle))[
                "p99Us"
            ]
            for cycle, order in enumerate(ORDERS)
        }
        blocks.extend(trial)
        if instrumented:
            for arm, samples in phase_samples(data).items():
                phases[arm].extend(samples)
    report = {
        "trials": trials,
        "combined": metrics(intervals(blocks)),
        "originalBatches": original_batches(blocks),
        "p99ByTrialAndOrder": per_order,
        "byRows": {
            str(size): metrics(intervals(blocks, rows=size)) for size in (0, 3, 8)
        },
        "byOrder": {
            "-".join(ARMS[i] for i in order): metrics(intervals(blocks, cycle=cycle))
            for cycle, order in enumerate(ORDERS)
        },
    }
    if instrumented:
        report["phases"] = phase_report(phases)
    return report


def paired_passes(folder, source, baseline):
    """Pool forward and reverse trials only when binary identities match across passes."""
    blocks = []
    positions = {position: [] for position in ("first", "second", "third")}
    captures = set()
    identity = None
    for study, subdir in (("tail-rotation", "balanced"), ("tail-reverse", "reverse")):
        controls = pages.CROSSOVER_CONTROLS[study]
        paths = pages.repeated_probe(folder / subdir, pages.probe_trials(study))
        for name, path in paths.items():
            manifest = read_json(path / "inputs.json")
            binaries = manifest["client"], manifest["builds"]
            if identity is None:
                identity = binaries
            if binaries != identity or manifest["trial"] in captures:
                raise ValueError(
                    "Expected independent captures of the same rotation binaries"
                )
            captures.add(manifest["trial"])
            record = pages.crossover_record(path, source, baseline, study, controls)
            trial = checked_rotation(record, pages.rotation_index(study, name))
            load_slot = record["loadOrder"].index(ARMS.index("direct"))
            position = ("first", "second", "third")[load_slot]
            positions[position].extend(trial)
            blocks.extend(trial)
    return {
        "combined": metrics(intervals(blocks)),
        "byLoadPosition": {
            name: metrics(intervals(group)) for name, group in positions.items()
        },
        "byRows": {
            str(size): metrics(intervals(blocks, rows=size)) for size in (0, 3, 8)
        },
        "originalBatches": original_batches(blocks),
    }
