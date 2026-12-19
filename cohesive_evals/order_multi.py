"""Check two-line inventory lock schedules and PostgreSQL victim retries offline."""

from enum import Enum, auto
from statistics import median

from cohesive_evals import order_placement
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.load import percentile

SATURATION_RATES = {
    f"{rate}cps-first": rate
    for rate in (8000, 12000, 16000, 20000, 25000, 32000, 48000, 64000)
}
FINE_RATES = {f"{rate}cps-first": rate for rate in (4000, 6000, 10000, 14000, 18000)}
NARROW_RATES = {f"{rate}cps-first": rate for rate in range(6000, 14001, 2000)}
UPPER_RATES = {f"{rate}cps-first": rate for rate in range(16000, 24001, 2000)}
ALL_RATES = SATURATION_RATES | FINE_RATES | NARROW_RATES | UPPER_RATES
READ_LOADS = {
    f"8ms-{reads}r-{position}": reads
    for reads in (0, 1, 4, 9)
    for position in ("first", "last")
}
SCENARIOS = (("disjoint", 8, 8), ("ordered", 8, 4), ("opposed", 8, 4))
OVERLAP = (("ordered", 8, 4), ("hot-first", 8, 8), ("hot-last", 8, 8))
# All clients in each wave share one SKU. The third field is its initial stock.
SCARCITY = (
    ("full-first", 8, 8),
    ("limited-first", 8, 4),
    ("full-last", 8, 8),
    ("limited-last", 8, 4),
)
# The third field is the mean shared stock over a complete cycle.
TRAFFIC = tuple(
    (name, 8, 4)
    for name in ("wave-even", "flow-even", "wave-clustered", "flow-clustered")
)
QUANTITY = (
    ("uniform-full", 8, 16),
    ("mixed-full", 8, 16),
    ("uniform-limited", 8, 8),
    ("mixed-limited", 8, 8),
)
FAIRNESS = tuple(
    (name, 8, 4) for name in ("fixed-now", "random-now", "fixed-paced", "random-paced")
)
WIDTHS = (2, 5, 6, 7, 8, 9, 10)
LIMIT_WIDTHS = (13, 14, 15, 16)
LENGTHS = (matrix.COUNT, matrix.COUNT * 8)
RESETS = ("truncate", "delete", "discard")
DEADLOCK = "40P01"


class Schedule(Enum):
    """Distinguish uninstrumented runs from the pinned Npgsql dispatch profiles."""

    ORIGINAL = auto()
    CONTROL = auto()
    BEFORE = auto()
    AFTER = auto()
    PIPELINED = auto()
    REVERSED = auto()
    PIPELINE_PROFILE = auto()
    OCCUPANCY = auto()
    FINISH = auto()
    OVERLAP = auto()
    OVERLAP_REVERSED = auto()
    POPULAR_INITIAL = auto()
    POPULAR = auto()
    RESET_PLANS = auto()
    COMPACT_PLANS = auto()
    LENGTH = auto()
    LENGTH_REVERSED = auto()
    SCARCITY = auto()
    SCARCITY_REVERSED = auto()
    PREVIEW = auto()
    STOCK_PLANS = auto()
    TRAFFIC = auto()
    TRAFFIC_REVERSED = auto()
    FAIRNESS = auto()
    TEMPO = auto()
    QUANTITY = auto()
    QUANTITY_REVERSED = auto()
    WIDTH = auto()
    WIDTH_ORDERED = auto()
    BATCH_LIMIT = auto()
    VARIABLE = auto()
    MIXED_WIDTH = auto()
    ARRIVALS = auto()
    SHARED_STOCK = auto()
    READ_WRITE = auto()
    SATURATION = auto()
    SATURATION_FINE = auto()
    ISOLATED = auto()
    NARROW = auto()
    UPPER = auto()
    PRESSURE = auto()
    FOREACH = auto()

    @property
    def quiet_host(self):
        """Require physical CPU checks for the adjacent grids and connection profile."""
        return self in (
            Schedule.NARROW,
            Schedule.UPPER,
            Schedule.PRESSURE,
            Schedule.FOREACH,
        )

    @property
    def isolated(self):
        """Select sustained sweeps with disjoint client and database CPUs."""
        return self == Schedule.ISOLATED or self.quiet_host

    @property
    def rates(self):
        """Map saturation scenarios to offered application calls per second."""
        if self == Schedule.SATURATION:
            return SATURATION_RATES
        if self == Schedule.SATURATION_FINE:
            return FINE_RATES
        if self == Schedule.NARROW:
            return NARROW_RATES
        if self == Schedule.PRESSURE:
            return {"20000cps-first": 20000}
        if self == Schedule.FOREACH:
            return {"20000cps-first": 20000, "32000cps-first": 32000}
        if self == Schedule.UPPER:
            return UPPER_RATES
        if self == Schedule.ISOLATED:
            return {
                f"{rate}cps-first": rate for rate in (8000, 14000, 20000, 25000, 32000)
            }
        return {}

    @property
    def shared_stock(self):
        """Identify schedules where buyers need one or both scarce items."""
        return self in (Schedule.SHARED_STOCK, Schedule.READ_WRITE) or bool(self.rates)

    @property
    def scheduled_arrivals(self):
        """Identify open-loop runs with absolute per-buyer deadlines."""
        return self == Schedule.ARRIVALS or self.shared_stock

    @property
    def mixed_width(self):
        """Identify schedules with a different basket size for each buyer."""
        return self == Schedule.MIXED_WIDTH or self.scheduled_arrivals

    @property
    def width(self):
        """Identify matched lock-count studies with a separate warmed wire probe."""
        return bool(self.widths)

    @property
    def widths(self):
        """Return lock counts in the native driver's rotation order for each width study."""
        if self.mixed_width:
            return (2, 5, 8, 10, 15)
        if self == Schedule.VARIABLE:
            return tuple(range(1, 17))
        if self == Schedule.BATCH_LIMIT:
            return LIMIT_WIDTHS
        if self in (Schedule.WIDTH, Schedule.WIDTH_ORDERED):
            return WIDTHS
        return ()

    @property
    def quantity(self):
        """Identify the equal-demand runs that vary units per basket."""
        return self in (Schedule.QUANTITY, Schedule.QUANTITY_REVERSED)

    @property
    def fairness(self):
        """Select the matched buyer schedules with multiple disjoint cohorts per sample."""
        return self in (Schedule.FAIRNESS, Schedule.TEMPO)

    @property
    def traffic(self):
        """Identify the closed-loop comparison with a matched barrier control."""
        return self in (Schedule.TRAFFIC, Schedule.TRAFFIC_REVERSED)

    @property
    def scarcity(self):
        """Time independent inventory races with either enough or half the required stock."""
        return self in (
            Schedule.QUANTITY,
            Schedule.QUANTITY_REVERSED,
            Schedule.SCARCITY,
            Schedule.SCARCITY_REVERSED,
            Schedule.PREVIEW,
            Schedule.STOCK_PLANS,
        )

    @property
    def by_length(self):
        """Compare a short and extended run with identical SKU contention."""
        return self in (Schedule.LENGTH, Schedule.LENGTH_REVERSED)

    @property
    def plans(self):
        """Identify the SQL counters sampled after the first wave and after all orders."""
        return self in (Schedule.RESET_PLANS, Schedule.COMPACT_PLANS)

    @property
    def popular(self):
        """Select the hot-last clock profiles, with or without the overlap marker."""
        return self in (Schedule.POPULAR_INITIAL, Schedule.POPULAR)

    @property
    def overlapping(self):
        """Identify baskets with a single common SKU and one lane-specific SKU."""
        return (
            self.traffic
            or self.fairness
            or self.scarcity
            or self.plans
            or self.popular
            or self.by_length
            or self in (Schedule.OVERLAP, Schedule.OVERLAP_REVERSED)
        )

    @property
    def scenarios(self):
        """Choose the pinned case rotation and number of distinct baskets per wave."""
        if self.rates:
            return tuple((name, 8, 4) for name in self.rates)
        if self == Schedule.READ_WRITE:
            return tuple((name, 8, 4) for name in READ_LOADS)
        if self.scheduled_arrivals:
            return tuple(
                (f"{window}ms-{position}", 8, 4)
                for window in (0, 8, 40, 200)
                for position in ("first", "last")
            )
        if self == Schedule.MIXED_WIDTH:
            # Capacity is measured in successful orders, each taking two units.
            return tuple(
                (f"{mix}-{level}-{position}", 8, capacity)
                for mix in ("uniform", "mixed")
                for level, capacity in (("full", 8), ("limited", 4))
                for position in ("first", "last")
            )
        if self.width:
            return tuple(
                (f"{layout}-{width}", 8, width)
                for width in self.widths
                for layout in ("disjoint", "shared")
            )
        if self.quantity:
            return QUANTITY
        if self == Schedule.TEMPO:
            return (("random-tempo-paced", 8, 4),)
        if self == Schedule.FAIRNESS:
            return FAIRNESS
        if self.traffic:
            return TRAFFIC
        if self.scarcity:
            return SCARCITY
        return OVERLAP if self.overlapping else SCENARIOS

    @property
    def comparator(self):
        """Return the earlier SDK policy in matched runs with bounded deadlock retries."""
        return {
            Schedule.CONTROL: "serial",
            Schedule.PIPELINED: "batched",
            Schedule.REVERSED: "batched",
            Schedule.OCCUPANCY: "batched",
            Schedule.FINISH: "batched",
            Schedule.OVERLAP: "batched",
            Schedule.OVERLAP_REVERSED: "batched",
            Schedule.POPULAR_INITIAL: "batched",
            Schedule.POPULAR: "batched",
        }.get(self)

    @property
    def profiled(self):
        """Keep instrumented timings separate from ordinary throughput."""
        return (
            self.plans
            or self.popular
            or self
            in (
                Schedule.BEFORE,
                Schedule.AFTER,
                Schedule.PIPELINE_PROFILE,
                Schedule.OCCUPANCY,
                Schedule.FINISH,
            )
        )


def preflight(check):
    """Require one victim, a winner-only snapshot and a canonical retry of the victim."""
    keys = ["sku0", "sku1"]
    victim = check["victim"]
    if (
        type(victim) is not int
        or victim not in (0, 1)
        or check["canonical"] != keys
        or sorted(check["held"]) != keys
        or check["states"] != [DEADLOCK if i == victim else None for i in range(2)]
        or check["beforeRetry"] != 1 - victim
        or check["retryLocks"] != keys
        or check["afterRetry"] != [0, 1]
        or check["insufficientRolledBack"] is not True
    ):
        raise ValueError("Incorrect lock order, rollback or deadlock recovery")


def basket_outcomes(row, scenario, group_stock, quantities=None):
    """Check lock keys and exact stock consumption per SKU and split service times by outcome."""
    name, clients, capacity = scenario
    winners = []
    rejected = []
    for i, (first, second, placed, elapsed) in enumerate(
        zip(row["first"], row["second"], row["placed"], row["ticks"], strict=True)
    ):
        wave, lane = divmod(i, clients)
        common = wave * (clients + 1)
        expected = [f"sku{common}", f"sku{common + 1 + lane}"]
        if group_stock is not None or name.endswith("-last"):
            expected.reverse()
        if [first, second] != expected or type(placed) is not bool:
            raise ValueError("Invalid basket or placement outcome")
        (winners if placed else rejected).append(elapsed)
        if lane == 0:
            remaining = capacity if group_stock is None else group_stock[wave]
            smallest_rejected = None
        units = 1 if quantities is None else quantities[i]
        if placed:
            remaining -= units
        elif smallest_rejected is None or units < smallest_rejected:
            smallest_rejected = units
        if lane == clients - 1:
            # Stock only decreases. At the end no rejected order may still fit.
            if quantities is None and remaining != 0:
                raise ValueError("Wrong number of placed orders in a wave")
            if remaining < 0 or (
                smallest_rejected is not None and smallest_rejected <= remaining
            ):
                raise ValueError("Oversold inventory or rejected a basket that fits")
    return winners, rejected


def scarcity_metrics(
    row, scenario, frequency, *, counters=False, group_stock=None, quantities=None
):
    """Reconstruct both keys and enforce the winner count per wave, independent of lane order."""
    _, clients, capacity = scenario
    count = matrix.COUNT
    if (
        row["capacity"] != capacity
        or any((key in row) != counters for key in ("initial", "statements"))
        or row["verified"] != count
        or type(row["cpuNs"]) is not int
        or row["cpuNs"] <= 0
        or any(
            k in row
            for k in (
                "retries",
                "retryErrors",
                "states",
                "client",
                "server",
            )
        )
    ):
        raise ValueError("Unexpected stockout batch")
    metrics = order_placement.attempt_metrics(row, clients, frequency, count)
    winners, rejected = basket_outcomes(row, scenario, group_stock, quantities)
    metrics.update(
        placed=len(winners),
        rejected=len(rejected),
        cpuUs=row["cpuNs"] / (1000 * count),
        ordersPerSecond=len(winners) * frequency / row["elapsed"],
        placedP50Us=median(winners) / 1000,
    )
    ticks = row["ticks"]
    tail = ticks.index(percentile(ticks))
    metrics.update(
        firstWaveTail=tail < clients,
        rejectedTail=not row["placed"][tail],
        laterP99Us=percentile(ticks[clients:]) / 1000,
    )
    if rejected:
        metrics["rejectedP50Us"] = median(rejected) / 1000
    return metrics


def first_starters(times, clients, capacity, *, omit_ties=False):
    """Select the first buyers per SKU, optionally excluding tied allocation boundaries."""
    first = set()
    for base in range(0, len(times), clients):
        order = sorted(range(base, base + clients), key=times.__getitem__)
        if omit_ties and times[order[capacity - 1]] == times[order[capacity]]:
            continue
        first.update(order[:capacity])
    return first


def wave_overlaps(row, clients):
    """Verify per-buyer clocks and count boundaries crossed before a wave completes."""
    starts = row.get("starts")
    if (
        not isinstance(starts, list)
        or len(starts) != matrix.COUNT
        or any(type(n) is not int or n < 0 for n in starts)
    ):
        raise ValueError("Invalid buyer start times")
    ends = [
        start + duration for start, duration in zip(starts, row["ticks"], strict=True)
    ]
    if max(ends) > row["elapsed"] or any(
        starts[i] < ends[i - clients] for i in range(clients, matrix.COUNT)
    ):
        raise ValueError("Requests overlap on the same buyer or exceed the batch")
    # A group overlaps if its first request starts before the previous group's
    # last response. This is observed from clocks, independent of the driver label.
    return sum(
        min(starts[i : i + clients]) < max(ends[i - clients : i])
        for i in range(clients, matrix.COUNT, clients)
    )


def quantity_metrics(row, scenario, frequency, trial, round_index):
    """Check the demand mix and remaining units without assuming who wins concurrent locks."""
    name, clients, capacity = scenario
    groups = matrix.COUNT // clients
    sizes = [2] * matrix.COUNT
    if name.startswith("mixed-"):
        for i in range(matrix.COUNT):
            group, buyer = divmod(i, clients)
            large = (buyer + group // clients + round_index + trial) % 2
            sizes[i] = 3 if large else 1
    if row["quantities"] != sizes or any(type(q) is not int for q in row["quantities"]):
        raise ValueError("Incorrect requested quantities")
    stats = scarcity_metrics(
        row, scenario, frequency, group_stock=[capacity] * groups, quantities=sizes
    )
    if wave_overlaps(row, clients):
        raise ValueError("Overlapping quantity waves")
    starts = row["starts"]
    for group in range(groups):
        base = group * clients
        order = [
            base + (group + trial + round_index + j) % clients for j in range(clients)
        ]
        if order != sorted(order, key=starts.__getitem__):
            raise ValueError("Incorrect quantity launch order")
    totals = {}
    units = 0
    for size in sorted(set(sizes)):
        won = [row["placed"][i] for i, q in enumerate(sizes) if q == size]
        totals[str(size)] = {"attempts": len(won), "placed": sum(won)}
        units += sum(won) * size
    stats.update(
        bySize=totals,
        units=units,
        remaining=capacity * groups - units,
        unitsPerSecond=units * frequency / row["elapsed"],
    )
    return stats


def traffic_metrics(row, scenario, frequency):
    """Validate a closed-loop or barrier run, including the timeline of each buyer."""
    name, clients, _ = scenario
    groups = matrix.COUNT // clients
    if name.endswith("-clustered"):
        stock = [clients, clients, clients, clients, 0, 0, 0, 0] * (groups // 8)
    else:
        stock = [clients // 2] * groups
    if row.get("stock") != stock or any(type(n) is not int for n in row["stock"]):
        raise ValueError("Incorrect starting inventory")
    stats = scarcity_metrics(row, scenario, frequency, group_stock=stock)
    overlaps = wave_overlaps(row, clients)
    if name.startswith("wave-") and overlaps:
        raise ValueError("Wave started before the previous barrier")
    stats["overlaps"] = overlaps
    stats["buyerWins"] = [sum(row["placed"][i::clients]) for i in range(clients)]
    # Client start order is observable. PostgreSQL grant order is not.
    if name.endswith("-even"):
        early = first_starters(row["starts"], clients, clients // 2)
        stats["earlyWins"] = sum(row["placed"][i] for i in early)
    return stats


PREVIEW_STAGES = ("arguments", "decide", "project", "validate")


def preview_points(row, strategy):
    """Check each allocation record against the independently validated order outcome."""
    records = row.get("profile")
    if not isinstance(records, list) or len(records) != matrix.COUNT:
        raise ValueError("Missing per-attempt allocation records")
    points = []
    for placed, point in zip(row["placed"], records, strict=True):
        if (
            not isinstance(point, dict)
            or point.keys() != {*PREVIEW_STAGES, "preview", "reused", "evaluations"}
            or any(type(value) is not int or value < 0 for value in point.values())
        ):
            raise ValueError("Invalid allocation counters")
        previewed = point["preview"] > 0
        # Only a rejection on the second debit can discard prepared creations.
        eligible = strategy in ("Adaptive", "Always", "Pipelined") and (
            placed or row["scenario"] == "limited-last"
        )
        evaluated = previewed or (
            placed and strategy in ("Adaptive", "Always", "Pipelined", "Batched")
        )
        if (
            (previewed and not eligible)
            or (previewed and point["preview"] != sum(point[k] for k in PREVIEW_STAGES))
            or (point["arguments"] > 0) != previewed
            or point["reused"] != int(placed and previewed)
            or point["evaluations"] != (4 if evaluated else 0)
            or any(
                (point[k] > 0) != evaluated for k in ("decide", "project", "validate")
            )
        ):
            raise ValueError("Inconsistent creation preview or reuse")
        points.append((placed, point))
    return points


def preview_summary(rows, study):
    """Summarize synchronous allocation sites separately from uninstrumented performance."""
    totals = {"placed": 0, "rejected": 0}
    cases = {}
    for name, batches in rows.items():
        cases[name] = {}
        for arm in study.strategies:
            points = [p for batch in batches for p in batch[arm]["profile"]]
            result = {}
            for key in totals:
                group = [p for placed, p in points if placed == (key == "placed")]
                totals[key] += len(group)
                previews = [p for p in group if p["preview"]]
                result[key] = {
                    "attempts": len(group),
                    "previews": len(previews),
                    "reused": sum(p["reused"] for p in group),
                    "evaluations": sum(p["evaluations"] for p in group),
                    "medianPreviewBytes": {
                        field: median(p[field] for p in previews)
                        for field in (*PREVIEW_STAGES, "preview")
                    }
                    if previews
                    else {},
                }
            result["discardedBytesPerAttempt"] = sum(
                p["preview"] for placed, p in points if not placed
            ) / len(points)
            cases[name][arm] = result
    return {
        "sdk": study.revision,
        "attempts": sum(totals.values()),
        **totals,
        "cases": cases,
    }


def check_batch(
    row, scenario, trial, round_index, frequency, *, bounded=False, count=matrix.COUNT
):
    """Reconstruct both keys per request and admit at most one victim per contending pair."""
    name, clients, pairs = scenario
    if (
        row["pairs"] != pairs
        or row["verified"] != count
        or type(row["cpuNs"]) is not int
        or row["cpuNs"] <= 0
    ):
        raise ValueError("Incomplete two-line placement batch")
    metrics = order_placement.batch_metrics(row, clients, pairs, frequency, count=count)
    metrics["cpuUs"] = row["cpuNs"] / (1000 * count)
    requests = zip(
        range(count),
        row["first"],
        row["second"],
        row["states"],
        row["retries"],
        strict=True,
    )
    errors = row["retryErrors"] if bounded else [None] * count
    if len(errors) != count or (not bounded and "retryErrors" in row):
        raise ValueError("Unexpected retry schedule")
    for i, first, second, state, retries in requests:
        if name in ("hot-first", "hot-last"):
            # Every lane buys a different private SKU alongside the same sku0.
            keys = ["sku0", f"sku{i % clients + 1}"]
            if name == "hot-last":
                keys.reverse()
        else:
            pair = i % clients if name == "disjoint" else i % clients // 2
            keys = [f"sku{2 * pair}", f"sku{2 * pair + 1}"]
            if name == "opposed" and (i + trial + round_index) % 2:
                keys.reverse()
        if [first, second] != keys:
            raise ValueError("Wrong inventory lock sequence")
        if state is not None and (state != DEADLOCK or name != "opposed"):
            raise ValueError("Unexpected SQLSTATE or canonical deadlock")
        if errors[i] is not None and (
            not state or errors[i] not in ([DEADLOCK], [DEADLOCK, DEADLOCK])
        ):
            raise ValueError("Invalid retry SQLSTATE or retry cap")
        if retries != int(state == DEADLOCK) + len(errors[i] or []):
            raise ValueError("Unmatched deadlock retry")
        if i % 2 and retries and row["retries"][i - 1] and not bounded:
            raise ValueError("Multiple victims under single-retry schedule")
    if name == "hot-last":
        ticks = row["ticks"]
        # Removing a wave is a sensitivity check only. Keep the original p99 above.
        metrics["firstWaveTail"] = ticks.index(percentile(ticks)) < clients
        metrics["laterP99Us"] = percentile(ticks[clients:]) / 1000
    if bounded:
        metrics["repeatVictims"] = sum(len(item or []) for item in errors)
    return metrics


PIPELINE_PHASES = ("firstStockUs", "middleUs", "finalUs", "outsideUs", "requestUs")
PHASES = ("firstStockUs", "secondStockUs", "writesUs", "outsideUs", "requestUs")


def phases(row, commands, statements, schedule):
    """Check every Npgsql activity against pinned SQL and split each request into disjoint intervals."""
    batched = ("lock", "update", "lock", "combined")
    sdk = {
        Schedule.BEFORE: (
            "lock",
            "update",
            "lock",
            "update",
            "submit",
            "hold",
            "hold",
            "enqueue",
        ),
        Schedule.AFTER: batched,
        Schedule.PIPELINE_PROFILE: ("lock", "updateThenLock", "combined"),
    }[schedule]
    layout = {
        "ef": ("efLock", "efLock", "efSave"),
        "csharp": ("rawUpdate", "rawUpdate", "rawCreate"),
        "sdk": sdk,
        "batched": batched,
    }[row["arm"]]
    # The provider reports both batch statements in one activity. Never
    # attribute that whole interval to either the update or the lock alone.
    paired = schedule == Schedule.PIPELINE_PROFILE
    if paired:
        statements = statements | {
            "updateThenLock": statements["update"] + ";\n" + statements["lock"]
        }
    second = 2 if layout[1] == "update" else 1
    totals = dict.fromkeys(PIPELINE_PHASES if paired else PHASES, 0)
    if paired and row["arm"] == "batched":
        totals.update(firstUpdateUs=0, secondLockUs=0)
    for calls, elapsed in zip(row["calls"], row["ticks"], strict=True):
        durations = []
        for call, key in zip(calls, layout, strict=True):
            n = call["command"]
            if (
                type(n) is not int
                or not 0 <= n < len(commands)
                or commands[n] != statements[key]
                or type(call["ns"]) is not int
                or call["ns"] <= 0
            ):
                raise ValueError("Unexpected Npgsql command or duration")
            durations.append(call["ns"])
        outside = elapsed - sum(durations)
        if outside < 0:
            raise ValueError("Overlapping PostgreSQL activity")
        totals["firstStockUs"] += durations[0]
        if paired:
            totals["middleUs"] += sum(durations[1:-1])
            totals["finalUs"] += durations[-1]
            if row["arm"] == "batched":
                totals["firstUpdateUs"] += durations[1]
                totals["secondLockUs"] += durations[2]
        else:
            totals["secondStockUs"] += durations[second]
            totals["writesUs"] += sum(durations) - durations[0] - durations[second]
        totals["outsideUs"] += outside
        totals["requestUs"] += elapsed
    return {key: value / (1000 * matrix.COUNT) for key, value in totals.items()}


SERVER = ("secondLockUs", "toWriteUs", "toCommitUs")
CLIENT = ("betweenLocks", "prepare", "write", "finish", "commit")


def lock_metrics(row, *, selective):
    """Validate clocks and write totals, returning independent per-order means in µs."""
    count = matrix.COUNT
    if len(row["server"]) != count or len(row["client"]) != count:
        raise ValueError("Incomplete lock clocks")
    for i, (server, client) in enumerate(
        zip(row["server"], row["client"], strict=True)
    ):
        if (
            server["id"] != f"o{i}"
            or any(type(server[k]) is not int or server[k] <= 0 for k in SERVER)
            or any(
                type(client[k]) is not int or client[k] < int(k != "finish")
                for k in CLIENT
            )
            or sum(client.values()) > row["ticks"][i]
        ):
            raise ValueError("Invalid lock interval or order identity")

    # The clocks have different origins. Only sum intervals on the same clock.
    result = {k: sum(x[k] for x in row["server"]) / count for k in SERVER}
    result["heldUs"] = sum(result.values())
    result.update(
        {k + "Us": sum(x[k] for x in row["client"]) / (1000 * count) for k in CLIENT}
    )
    result["throughAckUs"] = sum(result[k + "Us"] for k in CLIENT)
    statements = row["statements"]
    save = checked_writes(statements, row["arm"], count, selective)
    result["saveUs"] = (
        sum(s["executionMs"] + s["planningMs"] for s in save) * 1000 / count
    )
    for metric in ("execution", "planning"):
        result[metric + "Us"] = sum(s[metric + "Ms"] for s in statements) * 1000 / count
    return result


def checked_writes(
    statements, arm, count, selective, *, first_updates=None, ordered=False
):
    """Check statement shapes and affected rows, then isolate the final save commands."""
    if not statements:
        raise ValueError("Missing PostgreSQL write statistics")
    if arm == "ef":
        expected = (
            ("INSERT INTO orders ", 1),
            ("INSERT INTO outbox ", 1),
            ("INSERT INTO reservations ", 2),
            ("UPDATE stock ", 2),
        )
    elif ordered:
        expected = (
            ('INSERT INTO "public"."orders" ', 1),
            ('INSERT INTO "public"."outbox" ', 1),
            ('INSERT INTO "public"."reservations" ', 2),
            ('UPDATE "public"."stock"', 1),
            ('WITH changed AS (UPDATE "public"."stock"', 1),
        )
        if " OFFSET " not in statements[-1]["sql"] or any(
            " RETURNING " not in stmt["sql"] for stmt in statements
        ):
            raise ValueError("Missing update fence or ordered confirmation")
    else:
        expected = (
            ('UPDATE "public"."stock"', 1),
            ('WITH w0 AS (UPDATE "public"."stock"', 1),
        )
        sql = statements[-1]["sql"]
        if (
            sql.count("ON CONFLICT") != (1 if selective else 4)
            or sql.count("count(*)") != (0 if selective else 5)
            or ("COALESCE" in sql) != selective
        ):
            raise ValueError("Wrong projected insert policy")
    final = []
    for item, (prefix, multiple) in zip(statements, expected, strict=True):
        # The SDK sends the first UPDATE with its second locking read.
        separate = arm != "ef" and prefix.startswith("UPDATE ")
        calls = (
            first_updates
            if separate and first_updates is not None
            else multiple * count
        )
        if (
            not item["sql"].startswith(prefix)
            or item["calls"] != calls
            or item["rows"] != item["calls"]
            or not item["executionMs"] > 0
            or not item["planningMs"] >= 0
        ):
            raise ValueError("Unexpected PostgreSQL write statistics")
        if not separate:
            final.append(item)
    return final


def plan_metrics(row, compact, *, stock=False, ordered=False):
    """Validate cumulative write counters and separate first-wave from later server work."""
    arm = row["arm"]
    # A losing request that locked the private SKU first already sent that
    # UPDATE. Count the rolled-back command, but exclude it from the final save.
    capacity = row["capacity"] if stock else 8
    waves = matrix.COUNT // 8
    first_updates = 8 if stock and row["scenario"].endswith("-last") else capacity
    early = checked_writes(
        row["initial"],
        arm,
        capacity,
        True,
        first_updates=first_updates,
        ordered=ordered,
    )
    all_writes = checked_writes(
        row["statements"],
        arm,
        capacity * waves,
        True,
        first_updates=first_updates * waves,
        ordered=ordered,
    )
    if arm != "ef" and not ordered:
        sql = early[-1]["sql"]
        if ("ON CONFLICT DO NOTHING" in sql) != compact or sql.count("SELECT") != (
            6 if compact else 7
        ):
            raise ValueError("Wrong conflict or prefix plan")
    for start, end in zip(row["initial"], row["statements"], strict=True):
        if (
            start["sql"] != end["sql"]
            or type(start["plans"]) is not int
            or type(end["plans"]) is not int
            or not 0 <= start["plans"] <= end["plans"]
            or any(end[k] < start[k] for k in ("planningMs", "executionMs"))
        ):
            raise ValueError("Inconsistent plan snapshots")
    metrics = {"firstPlans": sum(x["plans"] for x in early)}
    for name in ("planning", "execution"):
        first = sum(x[name + "Ms"] for x in early)
        total = sum(x[name + "Ms"] for x in all_writes)
        metrics[name + "Us"] = first * 1000 / capacity
        metrics["later" + name.title() + "Us"] = (
            (total - first) * 1000 / ((waves - 1) * capacity)
        )
    metrics["saveUs"] = metrics["planningUs"] + metrics["executionUs"]
    return metrics


def stock_plan_summary(rows, study):
    """Report final write costs per winner without timing interrupted batches."""
    fields = (
        "planningUs",
        "executionUs",
        "saveUs",
        "laterPlanningUs",
        "laterExecutionUs",
    )
    totals = {
        key: sum(
            point[key]
            for group in rows.values()
            for batch in group
            for point in batch.values()
        )
        for key in ("placed", "rejected")
    }
    return {
        "sdk": study.revision,
        "attempts": sum(totals.values()),
        **totals,
        "cases": {
            case: {
                **paired_phases(group, study.strategies, fields),
                "medianFirstWavePlans": {
                    arm: median(r[arm]["firstPlans"] for r in group)
                    for arm in study.strategies
                },
            }
            for case, group in rows.items()
        },
    }


def plan_summary(trials, study):
    """Pair reset treatments within rounds. Sampling between waves precludes throughput claims."""
    groups = {reset: [] for reset in RESETS}
    for index, name in enumerate(study.trials):
        for reset, batch in checked(
            trials[name], index, study.strategies, study.two_line
        ):
            groups[reset].append(batch)
    fields = (
        "planningUs",
        "executionUs",
        "saveUs",
        "laterPlanningUs",
        "laterExecutionUs",
        "p99Us",
        "laterP99Us",
    )
    return {
        "orders": sum(map(len, groups.values())) * matrix.COUNT * len(study.strategies),
        "resets": {
            reset: {
                **paired_phases(rows, study.strategies, fields),
                "sdkFasterRounds": {
                    arm: {
                        key: sum(r["sdk"][key] < r[arm][key] for r in rows)
                        for key in fields
                    }
                    for arm in study.strategies
                    if arm != "sdk"
                },
                "medianFirstWavePlans": {
                    arm: median(r[arm]["firstPlans"] for r in rows)
                    for arm in study.strategies
                },
                "firstWaveTails": {
                    arm: sum(r[arm]["firstWaveTail"] for r in rows)
                    for arm in study.strategies
                },
            }
            for reset, rows in groups.items()
        },
    }


def popular_metrics(row, *, matched):
    """Check the chain of eight grants per wave and four creations per SDK order."""
    result = lock_metrics(row, selective=True)
    result["popularUs"] = result["toWriteUs"] + result["toCommitUs"]
    handoffs = []
    for wave in range(0, matrix.COUNT, 8):
        # The first grant in a wave has no preceding commit in that wave.
        gaps = [
            x["handoffUs"]
            for x in row["server"][wave : wave + 8]
            if x["handoffUs"] is not None
        ]
        if len(gaps) != 7 or any(type(g) is not int or g <= 0 for g in gaps):
            raise ValueError("Invalid popular SKU handoff")
        handoffs.extend(gaps)
    result["handoffUs"] = sum(handoffs) / len(handoffs)

    sdk = row["arm"] != "ef"
    stages = ("decide", "project", "prepareBatch")
    fields = {*stages, "count"}
    if matched:
        fields.add("preview")
    previews = 0
    for item, client in zip(row["creation"], row["client"], strict=True):
        if (
            item.keys() != fields
            or any(type(v) is not int for v in item.values())
            or item["count"] != (4 if sdk else 0)
            or any(item[k] < 1 if sdk else item[k] != 0 for k in stages)
        ):
            raise ValueError("Incomplete creation profile")
        early = item.get("preview", 0)
        # A synchronous read can finish before the SDK has an opportunity to overlap.
        if early not in (0, 1) or (early and row["arm"] != "sdk"):
            raise ValueError("Unexpected early creation")
        limit = client["betweenLocks"] if early else item["prepareBatch"]
        if (
            item["prepareBatch"] > client["prepare"]
            or item["decide"] + item["project"] > limit
        ):
            raise ValueError("Creation outside the measured interval")
        previews += early
    for key in stages:
        result[key + "Us"] = sum(item[key] for item in row["creation"]) / (
            1000 * matrix.COUNT
        )
    result["evaluationUs"] = result["decideUs"] + result["projectUs"]
    result["previews"] = previews
    return result


def popular_summary(batches, strategies):
    """Pair hot-last clocks across arms, counting actual overlaps separately from timings."""
    fields = (
        *SERVER,
        "popularUs",
        "handoffUs",
        "saveUs",
        *(key + "Us" for key in CLIENT),
        "prepareBatchUs",
        "decideUs",
        "projectUs",
        "evaluationUs",
    )
    result = paired_phases(batches, strategies, fields)
    result["previewedSdkOrders"] = sum(batch["sdk"]["previews"] for batch in batches)
    return result


def lock_summary(batches, strategies):
    """Pair batch means within rounds, keeping server and client timings distinct."""
    fields = (
        *SERVER,
        "heldUs",
        *(k + "Us" for k in CLIENT),
        "executionUs",
        "planningUs",
        "saveUs",
        "throughAckUs",
    )

    result = paired_phases(batches, strategies, fields)
    result["sdkFasterRounds"] = {
        arm: {
            key: sum(batch["sdk"][key] < batch[arm][key] for batch in batches)
            for key in fields
        }
        for arm in strategies
        if arm != "sdk"
    }
    return result


def paired_phases(batches, strategies, fields):
    """Compare phase means within a rotation before aggregating across trials."""

    def medians(arm, reference=None):
        """Take the median after optional subtraction of the same round's control."""
        return {
            key: median(
                batch[arm][key] - (batch[reference][key] if reference else 0)
                for batch in batches
            )
            for key in fields
        }

    result = {
        "meanUsPerOrder": {arm: medians(arm) for arm in strategies},
        "sdkMinusEfUs": medians("sdk", "ef"),
    }
    if "batched" in strategies:
        result["sdkMinusBatchedUs"] = medians("sdk", "batched")
        result["batchedMinusEfUs"] = medians("batched", "ef")
    return result


def profile_summary(batches, strategies):
    """Pair SDK and EF within rounds, including queue time in the first lock call."""
    paired = "batched" in strategies
    result = paired_phases(batches, strategies, PIPELINE_PHASES if paired else PHASES)
    if paired:
        result["batchedMiddleUs"] = {
            key: median(batch["batched"][key] for batch in batches)
            for key in ("firstUpdateUs", "secondLockUs")
        }
    return result


FINISH_PHASES = (
    "return",
    "observe",
    "validate",
    "trace",
    "advance",
    "dispatch",
    "subject",
    "input",
    "pending",
    "terminalValue",
    "terminalState",
    "decision",
    "snapshot",
)
CLOCKS = (*FINISH_PHASES, "write", "commit")
FINISH_FIELDS = (*CLOCKS, "finish", "arguments", "outside", "request")


def finish_metrics(row):
    """Attribute elapsed time to measured stages for a batch and its p99 request."""
    ticks = row["ticks"]
    tail = ticks.index(percentile(ticks))
    points = []
    for elapsed, item in zip(ticks, row["stages"], strict=True):
        ns = item["ns"]
        if (
            item["operations"] != 4
            or ns.keys() != set(CLOCKS)
            or any(type(x) is not int or x <= 0 for x in ns.values())
            or sum(ns.values()) > elapsed
        ):
            raise ValueError("Invalid post-write reducer timings")
        # Outside includes work before the last write AND after commit acknowledgement.
        points.append(
            ns
            | {
                "request": elapsed,
                "finish": sum(ns[k] for k in FINISH_PHASES),
                "arguments": ns["subject"] + ns["input"],
                "outside": elapsed - sum(ns.values()),
            }
        )
    return {
        "meanUs": {
            k: sum(p[k] for p in points) / (1000 * len(points)) for k in FINISH_FIELDS
        },
        "p99RequestUs": {k: points[tail][k] / 1000 for k in FINISH_FIELDS},
    }


def validate_trial(data, index, strategies, schedule, sample_count):
    """Check trial identity and require the native rollback, shared-lock and retry controls."""
    if (
        data["trial"] != index
        or data["strategies"] != strategies
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["timeout"] != "10ms"
        or data["checks"].keys() != strategies.keys()
        or len(data["samples"]) != sample_count
    ):
        raise ValueError("Unexpected multi-item trial settings")
    for check in data["checks"].values():
        preflight(check)
        if schedule.quantity and check.get("partial") != [
            True,
            False,
            True,
        ]:
            raise ValueError("Incorrect partial-stock recovery")
        if schedule.overlapping:
            winners = check.get("winners", [])
            if (
                check.get("sharedLocks") != [["sku0", "sku8"], ["sku8", "sku0"]]
                or sorted(check.get("privateLocks", []))
                != [f"sku{i}" for i in range(1, 9)]
                or len(winners) != 4
                or any(type(lane) is not int or not 0 <= lane < 8 for lane in winners)
                or winners != sorted(set(winners))
            ):
                raise ValueError("Incorrect shared SKU lock preflight")


def checked(data, index, strategies, schedule, statements=None):
    """Yield paired rounds only after checking all controls and their rotated launch order."""
    arms = (
        tuple(reversed(strategies))
        if schedule
        in (
            Schedule.REVERSED,
            Schedule.OVERLAP_REVERSED,
            Schedule.LENGTH_REVERSED,
            Schedule.SCARCITY_REVERSED,
            Schedule.TRAFFIC_REVERSED,
            Schedule.QUANTITY_REVERSED,
        )
        else tuple(strategies)
    )
    by_length = schedule.by_length
    scenarios = (OVERLAP[-1],) * len(LENGTHS) if by_length else schedule.scenarios
    focus = "hot-last" if schedule.popular else "ordered"
    cases = 1 if schedule.profiled and not schedule.plans else len(scenarios)
    validate_trial(data, index, strategies, schedule, matrix.ROUNDS * cases * len(arms))
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(scenarios)):
            pos = (r + index + step) % len(scenarios)
            # Plan studies rotate three reset policies over the same private-then-popular basket.
            scenario = OVERLAP[-1] if schedule.plans else scenarios[pos]
            if schedule.profiled and not schedule.plans and scenario[0] != focus:
                continue
            batch = {}
            for j in range(len(arms)):
                # Alternate arms independently of the selected batch size.
                offset = 0 if by_length else pos
                arm = arms[(r + index + offset + j) % len(arms)]
                row = next(samples)
                if (row["round"], row["scenario"], row["arm"]) != (r, scenario[0], arm):
                    raise ValueError("Unpaired multi-item schedule")
                if schedule.quantity:
                    batch[arm] = quantity_metrics(
                        row, scenario, data["frequency"], index, r
                    )
                    continue
                if schedule.traffic:
                    batch[arm] = traffic_metrics(row, scenario, data["frequency"])
                    continue
                if schedule.scarcity:
                    counters = schedule == Schedule.STOCK_PLANS
                    batch[arm] = scarcity_metrics(
                        row, scenario, data["frequency"], counters=counters
                    )
                    if counters:
                        batch[arm].update(
                            plan_metrics(
                                row,
                                False,
                                stock=True,
                                ordered=strategies[arm] == "Ordered",
                            )
                        )
                    if schedule == Schedule.PREVIEW:
                        batch[arm]["profile"] = preview_points(row, strategies[arm])
                    elif "profile" in row:
                        raise ValueError(
                            "Unexpected instrumentation in stockout comparison"
                        )
                    continue
                batch[arm] = check_batch(
                    row,
                    scenario,
                    index,
                    r,
                    data["frequency"],
                    bounded=by_length
                    or schedule.plans
                    or schedule.comparator is not None,
                    count=LENGTHS[pos] if by_length else matrix.COUNT,
                )
                if schedule.plans:
                    if row["reset"] != RESETS[pos]:
                        raise ValueError("Unexpected fixture reset")
                    compact = schedule == Schedule.COMPACT_PLANS and arm == "sdk"
                    batch[arm].update(plan_metrics(row, compact))
                elif schedule.popular:
                    batch[arm].update(
                        popular_metrics(row, matched=schedule == Schedule.POPULAR)
                    )
                elif schedule == Schedule.FINISH:
                    batch[arm].update(finish_metrics(row))
                elif schedule == Schedule.OCCUPANCY:
                    batch[arm].update(
                        lock_metrics(row, selective=strategies[arm] == "Selective")
                    )
                elif schedule.profiled:
                    batch[arm].update(
                        phases(row, data["commands"], statements, schedule)
                    )
                elif any(
                    key in row
                    for key in (
                        "calls",
                        "server",
                        "client",
                        "statements",
                        "stages",
                        "creation",
                    )
                ):
                    raise ValueError("Instrumented placement in ordinary trial")
            if by_length:
                yield LENGTHS[pos], batch
            elif schedule.plans:
                yield RESETS[pos], batch
            else:
                yield scenario[0], batch
