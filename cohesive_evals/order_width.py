"""Verify basket-size trials and distinguish PostgreSQL replies from driver dispatches."""

from itertools import product
from statistics import median

from cohesive_evals import order_multi, order_placement
from cohesive_evals.order_details import matrix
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
    """Reconstruct each balanced launch permutation and require complete eight-buyer waves."""
    arms = tuple(study.strategies)
    cases = study.scenarios
    if (
        data["trial"] != trial
        or data["strategies"] != study.strategies
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["clients"] != 8
        or len(data["samples"]) != len(cases) * matrix.ROUNDS * len(arms)
    ):
        raise ValueError("Unexpected basket trial settings")
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(cases)):
            index = (r + trial + step) % len(cases)
            name, clients, width = cases[index]
            batch = {}
            for j in range(len(arms)):
                offset = -j if r % 2 else j
                arm = arms[(r + trial + index + offset) % len(arms)]
                row = next(samples)
                if (
                    (row["arm"], row["width"], row["round"]) != (arm, width, r)
                    or row["shared"] is not name.startswith("shared-")
                    or row["verified"] != matrix.COUNT
                    or type(row["cpuNs"]) is not int
                    or row["cpuNs"] <= 0
                ):
                    raise ValueError(
                        "Wrong basket size, placement count or arm rotation"
                    )
                stats = order_placement.attempt_metrics(
                    row, clients, data["frequency"], matrix.COUNT
                )
                if order_multi.wave_overlaps(row, clients):
                    raise ValueError("Overlapping waves")
                stats["cpuUs"] = row["cpuNs"] / (1000 * matrix.COUNT)
                stats["ordersPerSecond"] = stats.pop("attemptsPerSecond")
                batch[arm] = stats
            yield name, batch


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
    if study.two_line == order_multi.Schedule.BATCH_LIMIT:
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
