"""Separate client work from the bounded statement cost for the eight-line basket."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from math import ceil
from shutil import move
from statistics import mean, median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import basket, matrix
from cohesive_evals.order_details.load import percentile
from cohesive_evals.paired import TRIALS, compare

PHASES = ("Setup", "Execute", "Read", "Finish")


@dataclass(frozen=True)
class Probe:
    """Declare timed arms, paired comparisons and optional changes to the lookup fixture."""

    readers: tuple[str, ...] = basket.COST_READERS
    pairs: tuple[tuple[str, str], ...] = (
        ("sdk", "csharp"),
        ("raw", "csharp"),
        ("sdk", "raw"),
        ("schema", "sdk"),
    )
    clients: tuple[str, ...] = ()
    clocks: tuple[str, ...] = ()
    check: Callable[[dict], None] | None = None

    def patches(self, source):
        """Resolve client and SDK inputs separately so each applies to the intended export."""
        root = source.parent / "authoring/basket"
        client = (*basket.cost_patches(source), *(root / name for name in self.clients))
        return client, tuple(root / name for name in self.clocks)


def collect(source, sdk, work, baseline, *, probes=None):
    """Run isolated crossovers on the SDK of the verified explicit matrix."""
    matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    results = work / "results"
    results.mkdir()
    for name, probe in (PROBES if probes is None else probes).items():
        target = work / name
        target.mkdir()
        patches, clocks = probe.patches(source)
        archive = matrix.collect_trials(
            source,
            sdk,
            target,
            revision,
            patches,
            TRIALS,
            "basket",
            sdk_patches=clocks,
        )
        move(archive, results / name)
    return results


def check_variants(data):
    """Require the exact tenant and presence substitutions used by the fixture controls."""
    command = data["commands"]["sdk"]
    two = command.replace("$3", "$2").replace("$4", "TRUE")
    one = two.replace("$2", "'local'::text")
    if (
        command.count("$3") != 1
        or command.count("$4") != 1
        or two.count("$2") != 2
        or data["variants"] != {"two": two, "one": one}
    ):
        raise ValueError("Changed basket parameter controls")


def check_length(data):
    """Reject a padding control that changed anything except trailing spaces."""
    sql = data["commands"]["sdk"]
    variants = data["variants"]
    padded = variants["csharp"].ljust(len(sql))
    if (
        not len(variants["csharp"]) < len(variants["compact"]) < len(sql)
        or variants["padded"] != padded
    ):
        raise ValueError("Changed SQL length controls")


BINDS = Probe(
    readers=("four", "two", "one", "csharp"),
    pairs=(
        ("two", "four"),
        ("one", "two"),
        ("one", "four"),
        ("four", "csharp"),
        ("one", "csharp"),
    ),
    clients=("latency/binds.patch",),
    check=check_variants,
)
PROBES = {
    "cost": Probe(),
    "phases": Probe(clients=("latency/phases.patch",), clocks=("latency/clock.patch",)),
    "binds": BINDS,
    "length": Probe(
        readers=("raw", "compact", "padded", "csharp"),
        pairs=(
            ("compact", "raw"),
            ("padded", "csharp"),
            ("raw", "csharp"),
            ("compact", "csharp"),
            ("raw", "padded"),
        ),
        clients=("latency/length.patch",),
        check=check_length,
    ),
}


# Retain the same clocks and readers when only the prepared argument list changes.
READER_PROBES = {name: PROBES[name] for name in ("cost", "phases")}
TWO_SLOTS = {
    name: replace(probe, clients=(*probe.clients, "parameters/two.patch"))
    for name, probe in READER_PROBES.items()
}


def decoder_probe(name, variants, *, instrumentation="decode.patch", comparisons=()):
    """Compare one controlled substitution per arm, retaining the two-slot fixture and clocks."""
    base = TWO_SLOTS["phases"]
    return replace(
        base,
        clients=(*base.clients, f"decoder/{name}.patch"),
        clocks=(*base.clocks, f"decoder/{instrumentation}"),
        readers=("sdk", *variants),
        pairs=tuple((variant, "sdk") for variant in variants) + comparisons,
    )


DECODER_PROBES = {
    "fields": decoder_probe("fields", ("text", "integer", "marker")),
    "transfer": decoder_probe(
        "transfer", ("sync", "copy", "text"), comparisons=(("copy", "sync"),)
    ),
    "loop": decoder_probe(
        "loop",
        ("typed", "inline", "headers"),
        instrumentation="loop-clock.patch",
        comparisons=(("inline", "typed"), ("headers", "inline")),
    ),
}


def phase_metrics(records, name, ticks):
    """Check per-call accounting, then select the same calls across stages near total p99."""
    rows = []
    for record in records:
        if set(record["phases"]) != set(record["ticks"]):
            raise ValueError("Changed basket clock readers")
        rows.extend(record["phases"][name])
        if len(record["phases"][name]) != len(record["ticks"][name]):
            raise ValueError("Missing basket clock sample")
    for row, total in zip(rows, ticks, strict=True):
        if (
            set(row) != set(PHASES)
            or any(type(value) is not int or value <= 0 for value in row.values())
            or sum(row.values()) != total
        ):
            raise ValueError("Invalid basket clock sample")

    # Independent stage percentiles can refer to different calls. Use a band of
    # whole-call ranks around p99 for conditional means, including both endpoints.
    ordered = sorted(range(len(ticks)), key=ticks.__getitem__)
    tail = ordered[ceil(len(ticks) * 0.985) - 1 : ceil(len(ticks) * 0.995)]
    values = {"nearP99Total": mean(ticks[i] for i in tail)}
    for key in PHASES:
        values[f"median{key}"] = median(row[key] for row in rows)
        values[f"nearP99{key}"] = mean(rows[i][key] for i in tail)
    return values


def paired_metrics(blocks, probe):
    """Compare each metric within a balanced block before aggregating across processes."""
    result = {}
    for metric in blocks[0][probe.readers[0]]:
        times = {
            name: [block[name][metric] / 1000 for block in blocks]
            for name in probe.readers
        }
        result[metric] = {
            "medianUs": {name: median(values) for name, values in times.items()}
        }
        for a, b in probe.pairs:
            result[metric][f"{a}Vs{b.title()}"] = {
                **compare(times[a], times[b]),
                "deltaUs": median(
                    x - y for x, y in zip(times[a], times[b], strict=True)
                ),
            }
    return result


def summarize(folder, source, baseline, *, probes=None):
    """Verify every raw archive and compare only calls from the same probe and schedule."""
    result = {}
    for name, probe in (PROBES if probes is None else probes).items():
        patches, clocks = probe.patches(source)
        sdk, plans, trials = basket.lookup_trials(
            folder / name, source, baseline, (*patches, *clocks)
        )
        groups = {schedule: [] for schedule in basket.SCHEDULES}
        for trial, data in enumerate(trials.values()):
            if probe.check:
                probe.check(data)
            for schedule, durations, records in basket.timed_blocks(
                data, trial, probe.readers
            ):
                metrics = {}
                for reader, ticks in durations.items():
                    values = {"p50": median(ticks), "p99": percentile(ticks)}
                    if probe.clocks:
                        values.update(phase_metrics(records, reader, ticks))
                    metrics[reader] = values
                groups[schedule].append(metrics)
        result[name] = {
            "sdk": sdk,
            "calls": len(trials)
            * matrix.ROUNDS
            * basket.calls_per_schedule_block(probe.readers),
            "setupPlans": plans,
            **{
                schedule: paired_metrics(blocks, probe)
                for schedule, blocks in groups.items()
            },
        }
    return result
