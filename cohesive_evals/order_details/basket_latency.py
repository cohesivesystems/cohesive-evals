"""Separate execution, row decoding and assembly costs in native order reads."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from math import ceil
from shutil import move
from statistics import mean, median

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details import basket, matrix
from cohesive_evals.order_details.fixture import plan_nodes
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
    split_execute: bool = False
    direct_limit: bool = False
    plans_only: bool = False
    operation = "basket"
    evidence_key = "setupPlans"
    phases = PHASES

    def patches(self, source):
        """Resolve client and SDK inputs separately so each applies to the intended export."""
        root = source.parent / "authoring/basket"
        client = (*basket.cost_patches(source), *(root / name for name in self.clients))
        return client, tuple(root / name for name in self.clocks)

    def verified(self, folder, source, baseline, patches):
        """Require the pinned basket definitions, runtime and lookup plans."""
        return basket.lookup_trials(
            folder, source, baseline, patches, direct=self.direct_limit
        )


class SiblingProbe(Probe):
    """Reuse the permutation schedule with a joined detail query and a split assembly clock."""

    operation = "siblings"
    evidence_key = "backendMedianUs"
    phases = ("Setup", "Execute", "Read", "Admit", "Construct", "Finish")

    def patches(self, source):
        """Instrument an isolated SDK export without modifying the reference matrix."""
        root = source.parent / "siblings/cost"
        client = (*basket.patches(source), *(root / name for name in self.clients))
        clock = source.parent / "authoring/basket/latency/clock.patch"
        return client, (clock, *(root / name for name in self.clocks))

    def verified(self, folder, source, baseline, patches):
        """Match each run to the compiled detail reader, SDK revision and database image."""
        reference = matrix.replay(baseline, source)
        sdk = read_json(baseline / "inputs.json")["sdk"]
        if read_json(folder / "inputs.json")["sdk"] != sdk:
            raise ValueError("Changed sibling SDK")
        trials = matrix.verified_trials(folder, source, patches, TRIALS)
        plans = {}
        for index, (name, data) in enumerate(trials.items()):
            runtime = {"postgres": data["postgresImage"], "dotnet": data["runtimes"]}
            if (
                runtime != reference["runtime"]
                or data["strategies"] != reference["strategies"]
                or data["strategies"]["detail"] is not True
            ):
                raise ValueError("Changed sibling runtime or projection")
            if self.plans_only:
                plans[name] = scaled_plans(data, index)
            elif "raw" in self.readers:
                plans[name] = sibling_plans(data)
        return sdk, plans, trials


def sibling_plans(data):
    """Verify the extra predicates and 24-row generic plans before comparing server times."""
    commands = data["commands"]
    arms = {"csharp", "raw", "filtered"}
    if any(set(data[key]) != arms for key in ("commands", "plans", "backend")):
        raise ValueError("Changed sibling SQL controls")
    expected = commands["raw"]
    for table in ("lines", "notes"):
        key = f'"{table}"."order_id"'
        join = f'(("orders"."id" COLLATE "C") = ({key} COLLATE "C"))'
        if expected.count(join) != 1:
            raise ValueError("Unexpected sibling join")
        expected = expected.replace(join, f"({join} AND {key} = $1)")
    if expected != commands["filtered"] or not expected.endswith(" LIMIT 65"):
        raise ValueError("Unexpected sibling filter or limit")
    result = {}
    for arm, plan in data["plans"].items():
        tables = {p["Relation Name"] for p in plan_nodes(plan) if "Relation Name" in p}
        if tables != {"orders", "lines", "notes"} or plan["Actual Rows"] != 24:
            raise ValueError("Unexpected sibling plan")
        result[arm] = backend_median(data["backend"][arm])
    return result


def scaled_plans(data, index):
    """Check rotated index layouts and the fixed order population before summarizing plans."""
    layouts = ("heap", "native", "ordinal")
    trials = data["evidence"]
    if data["trial"] != index or tuple(trials) != layouts[index:] + layouts[:index]:
        raise ValueError("Changed sibling index schedule")
    result = {}
    for layout, sample in trials.items():
        # The optional sibling case already contributes one note to order two.
        if (sample["lineCount"], sample["noteCount"]) != (1024 * 8, 1024 * 3 + 1):
            raise ValueError("Changed sibling table sizes")
        times = sibling_plans({**sample, "commands": data["commands"]})
        result[layout] = {}
        for key, plan in sample["plans"].items():
            indexes = sorted(
                n["Index Name"]
                for n in plan_nodes(plan)
                if n.get("Index Name") in ("line_ref", "note_ref")
            )
            if layout == "heap" and indexes:
                raise ValueError("Unexpected child index")
            result[layout][key] = {"medianUs": times[key], "childIndexes": indexes}
    return result


SIBLING_PROBES = {
    "timing": SiblingProbe(
        readers=("sdk", "csharp", "staged", "sequential"),
        pairs=(("sdk", "csharp"), ("sdk", "staged"), ("sequential", "staged")),
        clients=("phases.patch",),
        clocks=("assembly.patch",),
    ),
    "query": SiblingProbe(
        readers=("sdk", "csharp", "raw", "filtered"),
        pairs=(
            ("sdk", "csharp"),
            ("raw", "csharp"),
            ("sdk", "raw"),
            ("filtered", "raw"),
        ),
        clients=("phases.patch", "query.patch"),
        clocks=("assembly.patch",),
    ),
    "scale": SiblingProbe(
        readers=("sdk", "csharp", "raw", "filtered"),
        pairs=(),
        clients=("phases.patch", "query.patch", "scale.patch"),
        clocks=("assembly.patch",),
        plans_only=True,
    ),
}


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
            probe.operation,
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


EXECUTION_PHASES = ("Setup", "Submit", "Await", "Read", "Finish")


def execution_probe(readers, pairs, extra=()):
    """Layer task timing and server controls on the two-parameter prepared lookup."""
    base = TWO_SLOTS["phases"]
    return replace(
        base,
        readers=readers,
        pairs=pairs,
        clients=(*base.clients, "execute/submit.patch", *extra),
        split_execute=True,
    )


EXECUTION_PROBES = {
    "submit": execution_probe(
        ("raw", "compact", "padded", "csharp"),
        (
            ("raw", "csharp"),
            ("compact", "raw"),
            ("compact", "padded"),
            ("padded", "raw"),
        ),
    ),
    "shape": execution_probe(
        ("compact", "unlimited", "unmarked", "ordinary"),
        (("unlimited", "compact"), ("unmarked", "compact"), ("ordinary", "compact")),
        ("execute/shape.patch",),
    ),
    "witness": execution_probe(
        ("compact", "equality", "conditional", "unmarked"),
        (("equality", "compact"), ("conditional", "compact"), ("unmarked", "compact")),
        ("execute/witness.patch",),
    ),
}


DIRECT_LIMIT = {
    name: replace(
        probe, direct_limit=True, clients=(*probe.clients, "wire/narrow.patch")
    )
    for name, probe in TWO_SLOTS.items()
}


WIRE_PROBES = {
    "width": execution_probe(
        ("raw", "direct", "pruned", "csharp"),
        (("raw", "csharp"), ("direct", "raw"), ("pruned", "raw"), ("pruned", "direct")),
        ("wire/width.patch",),
    ),
    "features": execution_probe(
        ("raw", "pruned", "unmarked", "unlimited"),
        (("pruned", "raw"), ("unmarked", "raw"), ("unlimited", "raw")),
        ("wire/width.patch", "wire/features.patch"),
    ),
    "layout": execution_probe(
        ("raw", "clone", "direct", "narrow"),
        (
            ("clone", "raw"),
            ("direct", "raw"),
            ("direct", "clone"),
            ("narrow", "direct"),
            ("narrow", "clone"),
            ("narrow", "raw"),
        ),
        ("wire/width.patch", "wire/layout.patch"),
    ),
}


def check_wire(data):
    """Check the exact fixture-specific substitutions against the measured prepared command."""
    raw = data["commands"]["sdk"]
    sql = data["strategies"]["sdk"]["sql"]
    direct = f"{sql} LIMIT 65"
    key = 'bounded_result."slot_0", '
    marker = ', bounded_result."__presence__shape_entity_bench_line"'
    first = '"orders"."id" AS "slot_0", '
    if (
        not raw.startswith("SELECT " + key)
        or marker not in raw
        or not direct.startswith("SELECT " + first)
    ):
        raise ValueError("Unexpected bounded basket layout")
    pruned = raw.replace(key, "", 1)
    statements = data["variants"]
    if "clone" in statements:
        expected = {
            "clone": raw.replace("bounded_result", "BOUNDED_RESULT"),
            "direct": direct,
            "narrow": direct.replace(first, "", 1),
        }
    elif "unlimited" in statements:
        expected = {
            "pruned": pruned.ljust(len(raw)),
            "unmarked": raw.replace(marker, "", 1).ljust(len(raw)),
            "unlimited": raw.removesuffix("LIMIT 65").ljust(len(raw)),
        }
    else:
        expected = {
            "direct": direct,
            "pruned": pruned,
            "csharp": "SELECT o.id,l.id,l.units FROM orders o LEFT JOIN lines l ON l.order_id=o.id\nWHERE o.tenant='local' AND o.id=$1",
        }
    if statements != expected:
        raise ValueError("Changed basket wire controls")


def check_compact(data):
    """Verify the earlier controls on the compact handwritten statement."""
    statements = data["variants"]
    compact = statements["compact"]
    if "padded" in statements and statements["padded"] != compact.ljust(
        len(data["commands"]["sdk"])
    ):
        raise ValueError("Changed lookup padding")
    if "unlimited" in statements and any(
        len(sql) != len(compact) for sql in statements.values()
    ):
        raise ValueError("Changed equal-length controls")
    if any("o.tenant" not in sql or "o.id" not in sql for sql in statements.values()):
        raise ValueError("Missing lookup condition")
    if any("$2" not in sql for arm, sql in statements.items() if arm != "csharp"):
        raise ValueError("Missing tenant parameter")


def execution_evidence(trials, readers):
    """Validate the controlled SQL and report per-launch PostgreSQL medians in µs."""
    evidence = {}
    for name, data in trials.items():
        statements = data["variants"]
        if set(statements) != set(readers) - {"raw"} or set(data["backend"]) != set(
            readers
        ):
            raise ValueError("Changed execution control arms")
        if "compact" in statements:
            check_compact(data)
        else:
            check_wire(data)
        evidence[name] = {}
        for arm, times in data["backend"].items():
            evidence[name][arm] = backend_median(times)
    return evidence


def backend_median(times):
    """Return median server execution in microseconds after verifying all 96 EXPLAINs."""
    if len(times) != 96 or any(
        type(t) not in (int, float) or not 0 < t < float("inf") for t in times
    ):
        raise ValueError("Invalid PostgreSQL execution sample")
    return median(times) * 1000


def phase_metrics(records, name, ticks, *, split_execute=False, phases=PHASES):
    """Check per-call accounting, then select the same calls across stages near total p99."""
    rows = []
    for record in records:
        if set(record["phases"]) != set(record["ticks"]):
            raise ValueError("Changed basket clock readers")
        rows.extend(record["phases"][name])
        if len(record["phases"][name]) != len(record["ticks"][name]):
            raise ValueError("Missing basket clock sample")
    if split_execute:
        phases = EXECUTION_PHASES
    for row, total in zip(rows, ticks, strict=True):
        # Await can be shorter than a clock tick when the returned task is complete.
        if (
            set(row) != set(phases)
            or any(
                type(value) is not int
                or value
                < (0 if key == "Await" or (key == "Admit" and name != "sdk") else 1)
                for key, value in row.items()
            )
            or sum(row.values()) != total
        ):
            raise ValueError("Invalid basket clock sample")
    if split_execute:
        rows = [dict(row, Execute=row["Submit"] + row["Await"]) for row in rows]
        phases = (*phases, "Execute")

    if "Admit" in phases:
        rows = [dict(row, Assemble=row["Admit"] + row["Construct"]) for row in rows]
        phases = (*phases, "Assemble")
    # Independent stage percentiles can refer to different calls. Use a band of
    # whole-call ranks around p99 for conditional means, including both endpoints.
    ordered = sorted(range(len(ticks)), key=ticks.__getitem__)
    tail = ordered[ceil(len(ticks) * 0.985) - 1 : ceil(len(ticks) * 0.995)]
    values = {"nearP99Total": mean(ticks[i] for i in tail)}
    for key in phases:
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
        # Conventional C# groups during Read. Its empty Admit interval may
        # round to zero, so report substage durations without relative ratios.
        if metric.endswith(("Admit", "Construct")):
            continue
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
        sdk, plans, trials = probe.verified(
            folder / name,
            source,
            baseline,
            (*patches, *clocks),
        )
        if probe.plans_only:
            result[name] = {"sdk": sdk, "layouts": plans}
            continue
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
                        values.update(
                            phase_metrics(
                                records,
                                reader,
                                ticks,
                                split_execute=probe.split_execute,
                                phases=probe.phases,
                            )
                        )
                    metrics[reader] = values
                groups[schedule].append(metrics)
        result[name] = {
            "sdk": sdk,
            "calls": len(trials)
            * matrix.ROUNDS
            * basket.calls_per_schedule_block(probe.readers),
            probe.evidence_key: plans,
            **{
                schedule: paired_metrics(blocks, probe)
                for schedule, blocks in groups.items()
            },
        }
        if probe.split_execute:
            result[name]["backendMedianUs"] = execution_evidence(trials, probe.readers)
    return result
