"""Verify basket-size trials and distinguish PostgreSQL replies from driver dispatches."""

from collections import Counter
from itertools import product
from statistics import median

from cohesive_evals import (
    order_fairness,
    order_multi,
    order_placement,
    order_read_write,
    order_saturation,
)
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.load import percentile
from cohesive_evals.paired import compare

CREATION_LIMIT = 16

# The pinned provider prepends its pool reset and BEGIN to the first lock.
RESET = [
    "SET",
    "RESET",
    "CLOSE CURSOR ALL",
    "UNLISTEN",
    "SELECT 1",
    "DISCARD SEQUENCES",
    "DISCARD TEMP",
    "BEGIN",
]


def checked(
    data,
    trial,
    study,
    *,
    pool=8,
    reverse=False,
    warm_count=matrix.COUNT,
    diagnostic=None,
):
    """Verify the expected rotation and warmups before deriving extra metrics from expanded clocks."""
    arms = tuple(study.strategies)
    cases = study.scenarios
    arrivals = study.two_line.scheduled_arrivals
    saturation = bool(study.two_line.rates)
    count = order_saturation.ATTEMPTS if saturation else matrix.COUNT
    rounds = order_saturation.ROUNDS if saturation else matrix.ROUNDS
    isolated = study.two_line.isolated
    if isolated:
        rounds = 1
    if (
        data["trial"] != trial
        or data["strategies"] != study.strategies
        or (isolated and data["seconds"] != order_saturation.SECONDS)
        or (not isolated and data["count"] != count)
        or data["rounds"] != rounds
        or data["warmups"] != 2
        or (saturation and data.get("warmCount") != warm_count)
        or data["frequency"] != 1_000_000_000
        or data["clients"] != 8
        or (arrivals and data.get("pool") != pool)
        or len(data["samples"]) != len(cases) * rounds * len(arms)
    ):
        raise ValueError("Unexpected basket trial settings")
    samples = iter(data["samples"])
    for r in range(rounds):
        for step in range(len(cases)):
            index = (r + trial + step) % len(cases)
            if saturation:
                index = order_saturation.rate_index(trial, r, step, len(cases))
            name, clients, size = cases[index]
            compact = None
            if isolated:
                rate = study.two_line.rates[name]
                count = rate * order_saturation.SECONDS // 10
                compact = order_read_write.compact_plan(trial, r, count, rate)
            batch = {}
            for j in range(len(arms)):
                position = len(arms) - 1 - j if reverse else j
                offset = -position if r % 2 else position
                arm = arms[(r + trial + index + offset) % len(arms)]
                row = next(samples)
                if isolated:
                    row = row | {
                        "reads": order_read_write.expand_reads(row["reads"], compact)
                    }
                if (
                    (row["arm"], row["round"]) != (arm, r)
                    or row["verified"] != count
                    or type(row["cpuNs"]) is not int
                    or row["cpuNs"] <= 0
                ):
                    raise ValueError(
                        "Wrong basket size, placement count or arm rotation"
                    )
                # Open-loop launches may overlap across SKUs. The pool limits
                # connections, not in-flight attempts waiting to borrow one.
                stats = order_placement.attempt_metrics(
                    row,
                    count if arrivals else clients,
                    data["frequency"],
                    count,
                )
                if not arrivals and order_multi.wave_overlaps(row, clients):
                    raise ValueError("Overlapping waves")
                stats["cpuUs"] = row["cpuNs"] / (1000 * count)
                if study.two_line.shared_stock:
                    stats.update(
                        shared_metrics(row, cases[index], trial, r, data["frequency"])
                    )
                    if saturation or study.two_line == order_multi.Schedule.READ_WRITE:
                        stats.update(
                            order_read_write.checked_reads(
                                row,
                                trial,
                                r,
                                schedule=compact.schedule if compact else None,
                            )
                        )
                    if saturation:
                        stats.update(
                            order_saturation.pressure(
                                row, study.two_line.rates[name], isolated=isolated
                            )
                        )
                elif study.two_line.mixed_width:
                    stats.update(
                        mix_metrics(
                            row,
                            cases[index],
                            trial,
                            r,
                            data["frequency"],
                            arrivals=arrivals,
                        )
                    )
                elif row["width"] != size or row["shared"] is not name.startswith(
                    "shared-"
                ):
                    raise ValueError("Unexpected basket size or layout")
                else:
                    stats["ordersPerSecond"] = stats.pop("attemptsPerSecond")
                if isolated:
                    calls = count + stats["reads"]
                    stats.update(
                        stalls=row["stalls"],
                        cpuUsPerCall=row["cpuNs"] / (calls * 1000),
                        bytesPerCall=row["allocated"] / calls,
                    )
                    if study.two_line == order_multi.Schedule.PRESSURE:
                        reads = row["reads"]
                        delay = (
                            sum(row["starts"])
                            - sum(row["targets"])
                            + sum(reads["starts"])
                            - sum(reads["targets"])
                        )
                        stats["meanLagUs"] = delay / (1000 * calls)
                        stats["meanCallUs"] = (
                            sum(row["ticks"]) + sum(reads["ticks"])
                        ) / (1000 * calls)
                if diagnostic is not None:
                    stats.update(diagnostic(row))
                batch[arm] = stats
            yield name, batch


def shuffle(items, trial, round_index, group, stream):
    """Shuffle a fresh list in place using a separate deterministic stream per attribute."""
    for j in reversed(range(1, len(items))):
        k = order_fairness.draw(trial, round_index, group, stream, j, j + 1)
        items[j], items[k] = items[k], items[j]


def arrival_plan(trial, round_index, window, count, rate=None):
    """Rebuild independent arrival offsets and balanced size draws for each SKU."""
    sizes = []
    targets = []
    for group in range(count // 8):
        widths = [2, 2, 5, 5, 10, 10, 15, 15]
        shuffle(widths, trial, round_index, group, "width")
        sizes.extend(widths)
        for lane in range(8):
            offset = order_fairness.draw(
                trial, round_index, group, "arrival", lane, 1_000_000
            )
            targets.append(order_read_write.epoch(group, rate) + window * offset)
    return sizes, targets


def arrival_metrics(row, targets):
    """Check absolute launches and include scheduler delay in scheduled response time."""
    starts = row.get("starts")
    if (
        row.get("targets") != targets
        or any(type(t) is not int for t in row["targets"])
        or not isinstance(starts, list)
        or len(starts) != len(targets)
        or any(type(s) is not int for s in starts)
        or [starts[i] for i in sorted(range(len(targets)), key=targets.__getitem__)]
        != sorted(starts)
    ):
        raise ValueError("Incorrect arrival schedule or launch order")
    lag = [s - t for s, t in zip(starts, targets, strict=True)]
    scheduled = [delay + ticks for delay, ticks in zip(lag, row["ticks"], strict=True)]
    if min(lag) < 0 or any(
        t + s > row["elapsed"] for t, s in zip(targets, scheduled, strict=True)
    ):
        raise ValueError("Early arrival or completion outside batch")
    return {
        "p99LagUs": percentile(lag) / 1000,
        "p99ScheduledUs": percentile(scheduled) / 1000,
    }


def check_baskets(row, name, stock, count):
    """Require the scheduled inventory and one boolean decision per requested basket."""
    if (
        row["scenario"] != name
        or type(row["stock"]) is not int
        or row["stock"] != stock
        or len(row["keys"]) != count
        or len(row["placed"]) != count
        or any(type(value) is not bool for value in row["placed"])
    ):
        raise ValueError("Wrong mixed basket or inventory budget")


def mix_metrics(row, scenario, trial, round_index, frequency, *, arrivals=False):
    """Reconstruct every line key, balanced launch position and per-wave winner count."""
    name, clients, capacity = scenario
    count = matrix.COUNT
    check_baskets(row, name, 2 * capacity, count)
    if arrivals:
        window = int(name.split("ms-")[0])
        sizes, targets = arrival_plan(trial, round_index, window, count)
        timing = arrival_metrics(row, targets)
        timing["cutoffGaps"] = []
    else:
        rotation = (
            (2, 10, 15, 5, 10, 2, 5, 15)
            if name.startswith("mixed-")
            else (8,) * clients
        )
        sizes = [
            rotation[(i + i // clients + trial + round_index) % clients]
            for i in range(count)
        ]
        targets = list(range(count))
        timing = {}
    wins = [0] * clients
    early = Counter()
    attempts = Counter()
    accepted = Counter()
    placed = []
    rejected = []
    for start in range(0, count, clients):
        wave = start // clients
        end = start + clients
        if sum(row["placed"][start:end]) != capacity:
            raise ValueError("Oversold stock or rejected an order that fits")
        starts = row["starts"][start:end]
        if not arrivals and starts != sorted(starts):
            raise ValueError("Unexpected launch order")
        # The driver breaks ties by input index, including the simultaneous control.
        order = sorted(range(start, end), key=targets.__getitem__)
        if arrivals:
            # Timer coalescing can compress the scheduled gap across the last
            # available basket. Keep actual and intended separation distinct.
            before, after = order[capacity - 1 : capacity + 1]
            timing["cutoffGaps"].append(
                {
                    "scheduled": targets[after] - targets[before],
                    "actual": row["starts"][after] - row["starts"][before],
                    "lateWins": sum(row["placed"][i] for i in order[capacity:]),
                }
            )
        for rank, i in enumerate(order):
            width = sizes[i]
            if rank < capacity:
                early[width] += 1
            expected = [f"sku{j * count + i}" for j in range(width - 1)]
            expected.insert(
                0 if name.endswith("-first") else width - 1, f"sku{14 * count + wave}"
            )
            if row["keys"][i] != expected:
                raise ValueError("Incorrect mixed width, shared key or lock order")
            attempts[width] += 1
            if row["placed"][i]:
                placed.append(row["ticks"][i])
                accepted[width] += 1
                wins[rank] += 1
            else:
                rejected.append(row["ticks"][i])
    stats = basket_stats(
        row, frequency, placed, rejected, attempts, accepted, wins, timing
    )
    if arrivals:
        for size, counts in stats["bySize"].items():
            counts["early"] = early[int(size)]
    return stats


def basket_stats(row, frequency, placed, rejected, attempts, accepted, wins, timing):
    """Compute committed line and order rates while retaining stockout latency separately."""
    lines = sum(size * n for size, n in accepted.items())
    stats = {
        "placed": len(placed),
        "rejected": len(rejected),
        "lines": lines,
        "slotWins": wins,
        **timing,
        "ordersPerSecond": len(placed) * frequency / row["elapsed"],
        "linesPerSecond": lines * frequency / row["elapsed"],
        "placedP50Us": median(placed) / 1000,
        "bySize": {
            str(size): {"attempts": n, "placed": accepted[size]}
            for size, n in sorted(attempts.items())
        },
    }
    if rejected:
        stats["rejectedP50Us"] = median(rejected) / 1000
    return stats


def shared_group(row, order, needs, stock):
    """Verify both inventories and compute a serial baseline in scheduled arrival order."""
    remaining = {"A": stock, "B": stock}
    serial = set()
    for i in order:
        if all(remaining[item] for item in needs[i]):
            serial.add(i)
            for item in needs[i]:
                remaining[item] -= 1

    # Three single-item buyers per SKU guarantee both units must sell.
    # A rejection cannot be explained by a winner that has yet to start.
    earliest_exhaustion = {}
    for item in remaining:
        starts = [
            row["starts"][i] for i in order if row["placed"][i] and item in needs[i]
        ]
        if len(starts) != stock:
            raise ValueError("Incorrect shared stock consumption")
        earliest_exhaustion[item] = max(starts)
    for i in order:
        if not row["placed"][i] and row["starts"][i] + row["ticks"][i] < min(
            earliest_exhaustion[item] for item in needs[i]
        ):
            raise ValueError("Rejected before competing buyers started")
    return serial


def shared_metrics(row, scenario, trial, round_index, frequency):
    """Reconstruct two overlapping demands per group and verify all keys and outcomes."""
    name, clients, max_orders = scenario
    count = row["verified"]
    stock = max_orders // 2
    check_baskets(row, name, stock, count)
    rate = order_multi.ALL_RATES.get(name)
    window = 8 if rate else int(name.split("ms-")[0])
    sizes, targets = arrival_plan(trial, round_index, window, count, rate)
    timing = arrival_metrics(row, targets)
    by_need = {
        key: {"attempts": 0, "placed": 0, "serial": 0, "displaced": 0}
        for key in ("A", "B", "AB")
    }
    wins = [0] * clients
    accepted = Counter()
    placed = []
    rejected = []
    serial_lines = 0
    for start in range(0, count, clients):
        group = start // clients
        routes = ["A"] * 3 + ["B"] * 3 + ["AB"] * 2
        shuffle(routes, trial, round_index, group, "needs")
        needs = dict(enumerate(routes, start))
        order = sorted(needs, key=targets.__getitem__)
        shared = {"A": 14 * count + group * 2, "B": 14 * count + group * 2 + 1}
        for i in order:
            scarce = [f"sku{shared[item]}" for item in needs[i]]
            private = [f"sku{j * count + i}" for j in range(sizes[i] - len(scarce))]
            expected = scarce + private if name.endswith("-first") else private + scarce
            if row["keys"][i] != expected:
                raise ValueError("Incorrect overlapping basket or lock order")
        serial = shared_group(row, order, needs, stock)
        serial_lines += sum(sizes[i] for i in serial)
        for rank, i in enumerate(order):
            route = by_need[needs[i]]
            route["attempts"] += 1
            route["serial"] += int(i in serial)
            if row["placed"][i]:
                route["placed"] += 1
                placed.append(row["ticks"][i])
                accepted[sizes[i]] += 1
                wins[rank] += 1
            else:
                rejected.append(row["ticks"][i])
                route["displaced"] += int(i in serial)
    stats = basket_stats(
        row, frequency, placed, rejected, Counter(sizes), accepted, wins, timing
    )
    stats.update(byNeed=by_need, serialLines=serial_lines)
    return stats


def shared_totals(samples):
    """Count scheduled winners who lost and actual winners by scarce-item requirement."""
    totals = {
        need: {key: sum(s["byNeed"][need][key] for s in samples) for key in counts}
        for need, counts in samples[0]["byNeed"].items()
    }
    # Keep timing variation visible alongside who won each trial.
    trials = []
    for start in range(0, len(samples), matrix.ROUNDS):
        rows = samples[start : start + matrix.ROUNDS]
        trials.append(
            {
                "placed": sum(row["placed"] for row in rows),
                "both": sum(row["byNeed"]["AB"]["placed"] for row in rows),
                "lines": sum(row["lines"] for row in rows),
                "p99LagUs": median(row["p99LagUs"] for row in rows),
                "p99ScheduledUs": median(row["p99ScheduledUs"] for row in rows),
            }
        )
    return {
        "trials": trials,
        "byNeed": totals,
        "serialOrders": sum(t["serial"] for t in totals.values()),
        "placed": sum(s["placed"] for s in samples),
        "serialLines": sum(s["serialLines"] for s in samples),
        "displaced": sum(t["displaced"] for t in totals.values()),
    }


def cutoff_summary(samples):
    """Measure bunching at the stock boundary using the driver's millisecond timer unit."""
    gaps = [gap for sample in samples for gap in sample["cutoffGaps"]]
    close = [gap for gap in gaps if gap["actual"] < 1_000_000]
    return {
        "groups": len(gaps),
        "medianTargetUs": median(gap["scheduled"] for gap in gaps) / 1000,
        "medianActualUs": median(gap["actual"] for gap in gaps) / 1000,
        "under1ms": len(close),
        "lateWinsUnder1ms": sum(gap["lateWins"] for gap in close),
    }


def ordered_groups(width, limit):
    """Include header and event, allowing only the first group to share the update."""
    first = min(width + 2, limit)
    full, tail = divmod(width + 2 - first, CREATION_LIMIT)
    return [first] + [CREATION_LIMIT] * full + ([tail] if tail else [])


def creation_groups(check, *, ordered=False, limit=CREATION_LIMIT):
    """Predict creation groups from the checked trace and the pinned planning policy."""
    width = check["width"]
    trace = check["TraceOrder"]
    definition = check["DefinitionOrder"]
    if (
        len(trace) != 2 * width + 2
        or len(set(trace)) != len(trace)
        or definition != sorted(trace)
    ):
        raise ValueError("Incomplete or unordered SDK transition evidence")
    if ordered:
        return ordered_groups(width, limit)
    # These graphs have only independent creations after the inventory prefix.
    # Each eligible start claims unassigned successors, up to the SDK limit of 16.
    # A single remaining step is written separately.
    creates = trace[width:]
    claimed = set()
    lengths = {}
    for node in definition:
        if node not in creates or node in claimed:
            continue
        start = creates.index(node)
        run = []
        for successor in creates[start : start + CREATION_LIMIT]:
            if successor in claimed:
                break
            run.append(successor)
        if len(run) >= 2:
            claimed.update(run)
            lengths[start] = len(run)
    return [
        lengths.get(i, 1)
        for i, node in enumerate(creates)
        if i in lengths or node not in claimed
    ]


def provider(arm):
    """Both variable and fixed process arms exercise the same SDK wire protocol."""
    return "sdk" if arm in ("fixed", "foreach") else arm


def preflight(data, study):
    """Check rollback at the final lock and success for every size and implementation."""
    expected = [
        (width, arm, reject)
        for width in study.two_line.widths
        for arm in study.strategies
        for reject in (True, False)
    ]
    if (
        study.two_line
        in (
            order_multi.Schedule.BATCH_LIMIT,
            order_multi.Schedule.VARIABLE,
        )
        or study.two_line.mixed_width
    ):
        conflicts = [
            {
                "width": width,
                "arm": arm,
                "failure": "processes.atomic.conflict"
                if provider(arm) in ("sdk", "split")
                else "23505",
                "operations": 2 * width + 2
                if provider(arm) in ("sdk", "split")
                else None,
            }
            for width in study.two_line.widths
            for arm in study.strategies
        ]
        if data.get("conflicts") != conflicts:
            raise ValueError(
                "Missing final outbox conflict or incomplete operation prefix"
            )
    groups = {}
    traces = {}
    for check, (width, arm, reject) in zip(data["checks"], expected, strict=True):
        if (check["width"], check["arm"]) != (width, arm) or (
            check["reject"] is not reject or check["placed"] is not (not reject)
        ):
            raise ValueError("Unexpected final-lock preflight")
        if arm == "split" and not reject:
            if traces[width] != (check["DefinitionOrder"], check["TraceOrder"]):
                raise ValueError("Different operation order for the split control")
        elif provider(arm) == "sdk" and not reject:
            traces[width] = check["DefinitionOrder"], check["TraceOrder"]
            sizes = creation_groups(
                check,
                ordered=study.two_line != order_multi.Schedule.WIDTH,
                limit=study.ordered_limit,
            )
            if groups.setdefault(width, sizes) != sizes:
                raise ValueError("Different creation batches across SDK processes")
        elif check["TraceOrder"] is not None or check["DefinitionOrder"] is not None:
            raise ValueError("Unexpected success trace")
    return groups


def commands(arm, width, groups, *, grouped=False):
    """Describe the expected command completions in each request and reply exchange."""
    first = "UPDATE 1" if arm == "csharp" else "SELECT 1"
    turns = [[*RESET, first]]
    if arm == "sdk":
        if grouped and width >= 4:
            turns.append(["UPDATE 1"] + ["SELECT 1"] * (width - 1))
            turns.append(["UPDATE 1"] * (width - 2))
        else:
            turns.extend([["UPDATE 1", "SELECT 1"]] * (width - 1))
        # The final UPDATE uses a SELECT fence. A separate creation batch is a
        # data-modifying CTE with one SELECT tag, regardless of its insert count.
        if groups[0] == 1:
            turns.extend([["UPDATE 1"], ["INSERT 0 1"]])
        else:
            turns.append(["SELECT 1"] + ["INSERT 0 1"] * groups[0])
        # A lone remaining event uses an ordinary insert, not a creation CTE.
        turns.extend(["INSERT 0 1" if size == 1 else "SELECT 1"] for size in groups[1:])
    elif arm == "ef":
        turns.extend([["SELECT 1"]] * (width - 1))
        turns.append(["INSERT 0 1"] * (width + 2) + ["UPDATE 1"] * width)
    else:
        turns.extend([["UPDATE 1"]] * (width - 1))
        turns.append(["INSERT 0 1"])
    return turns + [["COMMIT"]]


def durations(sample, expected, inventory_trips):
    """Check framed backend replies and split measured relay time into non-overlapping phases."""
    turns = sample["turns"]
    if [turn["tags"] for turn in turns] != expected or any(
        turn["ready"] != (3 if index == 0 else 1) for index, turn in enumerate(turns)
    ):
        raise ValueError("Unexpected database exchange or missing synchronization")
    ticks = [turn["ticks"] for turn in turns]
    if any(type(t) is not int or t <= 0 for t in ticks) or (
        type(sample["elapsed"]) is not int or sum(ticks) > sample["elapsed"]
    ):
        raise ValueError("Invalid exchange clock")
    return {
        "roundTrips": len(turns),
        "inventoryUs": sum(ticks[:inventory_trips]) / 1000,
        "writesUs": sum(ticks[inventory_trips:-1]) / 1000,
        "commitUs": ticks[-1] / 1000,
        "relayUs": sum(ticks) / 1000,
        "elapsedUs": sample["elapsed"] / 1000,
    }


def inventory_trips(arm, width, study):
    """The grouped route uses the first lock, the remaining locks and the middle updates."""
    if study.grouped_updates and provider(arm) == "sdk" and width >= 4:
        return 3
    return width


def profile(trials, study):
    """Compare actual warmed request/reply turns to the preflight graph for every trial."""
    expected = [
        (width, arm) for width in study.two_line.widths for arm in study.strategies
    ]
    buckets = {pair: [] for pair in expected}
    groups = None
    for name in study.trials:
        data = trials[name]
        observed = preflight(data, study)
        if groups is not None and groups != observed:
            raise ValueError("Batch boundaries changed between trials")
        groups = observed
        for record, pair in zip(data["profiles"], expected, strict=True):
            width, arm = pair
            if (
                (record["width"], record["arm"]) != pair
                or record["warm"] != 8
                or len(record["samples"]) != 32
            ):
                raise ValueError("Incomplete sequential profile")
            if arm == "split":
                tags = commands("sdk", width, ordered_groups(width, CREATION_LIMIT))
            else:
                tags = commands(
                    provider(arm), width, groups[width], grouped=study.grouped_updates
                )
            for sample in record["samples"]:
                buckets[pair].append(
                    durations(sample, tags, inventory_trips(arm, width, study))
                )
    report = {}
    for (width, arm), samples in buckets.items():
        case = report.setdefault(str(width), {"sdkCreationGroups": groups[width]})
        case[arm] = {
            "orders": len(samples),
            "roundTrips": samples[0]["roundTrips"],
            "writeTrips": samples[0]["roundTrips"]
            - inventory_trips(arm, width, study)
            - 1,
            "medians": {
                metric: median(sample[metric] for sample in samples)
                for metric in samples[0]
                if metric.endswith("Us")
            },
        }
    return report


def variable_summary(trials, study):
    """Verify all lengths on one model, then check command tags on separate wire probes."""
    for index, name in enumerate(study.trials):
        trial = trials[name]
        if (
            trial["trial"] != index
            or trial["strategies"] != study.strategies
            or trial["frequency"] != 1_000_000_000
        ):
            raise ValueError("Unexpected variable basket settings")
        seen = set()
        for check in trial["checks"]:
            if check["arm"] == "sdk" and check["placed"]:
                trace = check["TraceOrder"]
                if seen.intersection(trace):
                    raise ValueError("Reused occurrence across basket lengths")
                seen.update(trace)
    wire = profile(trials, study)
    return {
        "orders": sum(
            row[arm]["orders"] for row in wire.values() for arm in study.strategies
        ),
        "wire": wire,
    }


def dispatch_summary(trials, study):
    """Recover alternating same-SQL pairs and retain trial-level delay variation."""
    buckets = {15: [], 16: []}
    for index, name in enumerate(study.trials):
        data = trials[name]
        if (
            data["trial"] != index
            or data["strategies"] != study.strategies
            or data["count"] != matrix.COUNT
            or data["frequency"] != 1_000_000_000
            or data["warm"] != 32
        ):
            raise ValueError("Unexpected prepared dispatch settings")
        widths = (16, 15) if index % 2 else (15, 16)
        schedule = product(widths, range(matrix.COUNT))
        for (width, i), row in zip(schedule, data["samples"], strict=True):
            split_first = (index + i) % 2 == 0
            if (
                (row["width"], row["i"]) != (width, i)
                or row["splitFirst"] is not split_first
                or any(type(row[k]) is not int or row[k] <= 0 for k in ("a", "b"))
            ):
                raise ValueError("Wrong submission order or invalid clock")
            split, together = (
                (row["a"], row["b"]) if split_first else (row["b"], row["a"])
            )
            buckets[width].append((split, together))
    cases = {}
    for width, pairs in buckets.items():
        split, together = zip(*pairs, strict=True)
        delays = [(a - b) / 1000 for a, b in pairs]
        cases[str(width)] = {
            "splitUs": median(split) / 1000,
            "togetherUs": median(together) / 1000,
            "extraUs": median(delays),
            "trialExtraUs": [
                median(delays[i : i + matrix.COUNT])
                for i in range(0, len(delays), matrix.COUNT)
            ],
            "togetherOverSplit": compare(together, split),
        }
    return {"pairs": sum(map(len, buckets.values())), "cases": cases}
