"""Verify basket-size trials and distinguish PostgreSQL replies from driver dispatches."""

from collections import Counter
from itertools import product
from statistics import median

from cohesive_evals import order_fairness, order_multi, order_placement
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


def checked(data, trial, study):
    """Reconstruct the arm rotation and verify synchronized or scheduled buyer groups."""
    arms = tuple(study.strategies)
    cases = study.scenarios
    arrivals = study.two_line == order_multi.Schedule.ARRIVALS
    if (
        data["trial"] != trial
        or data["strategies"] != study.strategies
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["clients"] != 8
        or (arrivals and data.get("pool") != 8)
        or len(data["samples"]) != len(cases) * matrix.ROUNDS * len(arms)
    ):
        raise ValueError("Unexpected basket trial settings")
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(cases)):
            index = (r + trial + step) % len(cases)
            name, clients, size = cases[index]
            batch = {}
            for j in range(len(arms)):
                offset = -j if r % 2 else j
                arm = arms[(r + trial + index + offset) % len(arms)]
                row = next(samples)
                if (
                    (row["arm"], row["round"]) != (arm, r)
                    or row["verified"] != matrix.COUNT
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
                    matrix.COUNT if arrivals else clients,
                    data["frequency"],
                    matrix.COUNT,
                )
                if not arrivals and order_multi.wave_overlaps(row, clients):
                    raise ValueError("Overlapping waves")
                stats["cpuUs"] = row["cpuNs"] / (1000 * matrix.COUNT)
                if study.two_line.mixed_width:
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
                batch[arm] = stats
            yield name, batch


def arrival_plan(trial, round_index, window, count):
    """Rebuild independent arrival offsets and balanced size draws for each SKU."""
    sizes = []
    targets = []
    for group in range(count // 8):
        widths = [2, 2, 5, 5, 10, 10, 15, 15]
        for j in reversed(range(1, len(widths))):
            k = order_fairness.draw(trial, round_index, group, "width", j, j + 1)
            widths[j], widths[k] = widths[k], widths[j]
        sizes.extend(widths)
        for lane in range(8):
            offset = order_fairness.draw(
                trial, round_index, group, "arrival", lane, 1_000_000
            )
            targets.append(group * 12_000_000 + window * offset)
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


def mix_metrics(row, scenario, trial, round_index, frequency, *, arrivals=False):
    """Reconstruct every line key, balanced launch position and per-wave winner count."""
    name, clients, capacity = scenario
    count = matrix.COUNT
    if (
        row["scenario"] != name
        or row["stock"] != 2 * capacity
        or len(row["keys"]) != count
        or len(row["placed"]) != count
        or any(type(value) is not bool for value in row["placed"])
    ):
        raise ValueError("Wrong mixed basket or inventory budget")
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
    if arrivals:
        for size, counts in stats["bySize"].items():
            counts["early"] = early[int(size)]
    if rejected:
        stats["rejectedP50Us"] = median(rejected) / 1000
    return stats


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


def preflight(data, study):
    """Check rollback at the final lock and success for every size and implementation."""
    expected = [
        (width, arm, reject)
        for width in study.two_line.widths
        for arm in study.strategies
        for reject in (True, False)
    ]
    if study.two_line in (
        order_multi.Schedule.BATCH_LIMIT,
        order_multi.Schedule.MIXED_WIDTH,
        order_multi.Schedule.ARRIVALS,
    ):
        conflicts = [
            {
                "width": width,
                "arm": arm,
                "failure": "processes.atomic.conflict"
                if arm in ("sdk", "split")
                else "23505",
                "operations": 2 * width + 2 if arm in ("sdk", "split") else None,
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
        elif arm == "sdk" and not reject:
            traces[width] = check["DefinitionOrder"], check["TraceOrder"]
            groups[width] = creation_groups(
                check,
                ordered=study.two_line != order_multi.Schedule.WIDTH,
                limit=study.ordered_limit,
            )
        elif check["TraceOrder"] is not None or check["DefinitionOrder"] is not None:
            raise ValueError("Unexpected success trace")
    return groups


def commands(arm, width, groups):
    """Describe the expected command completions in each request and reply exchange."""
    first = "UPDATE 1" if arm == "csharp" else "SELECT 1"
    turns = [[*RESET, first]]
    if arm == "sdk":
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


def durations(sample, expected, width):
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
        "inventoryUs": sum(ticks[:width]) / 1000,
        "writesUs": sum(ticks[width:-1]) / 1000,
        "commitUs": ticks[-1] / 1000,
        "relayUs": sum(ticks) / 1000,
        "elapsedUs": sample["elapsed"] / 1000,
    }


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
                tags = commands(arm, width, groups[width])
            for sample in record["samples"]:
                buckets[pair].append(durations(sample, tags, width))
    report = {}
    for (width, arm), samples in buckets.items():
        case = report.setdefault(str(width), {"sdkCreationGroups": groups[width]})
        case[arm] = {
            "orders": len(samples),
            "roundTrips": samples[0]["roundTrips"],
            "writeTrips": samples[0]["roundTrips"] - width - 1,
            "medians": {
                metric: median(sample[metric] for sample in samples)
                for metric in samples[0]
                if metric.endswith("Us")
            },
        }
    return report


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
