"""Compare paired sustained traffic windows without treating calls as replicates."""

from math import comb, sqrt
from statistics import median

from cohesive_evals import order_isolation, order_pool, order_saturation, order_width
from cohesive_evals.order_details.load import percentile
from cohesive_evals.paired import compare

# Rotate each implementation through all positions, then reverse the order
# within each database. Each of the six permutations leads exactly once.
LEADS = (
    ("sdk", "ef", "csharp"),
    ("ef", "csharp", "sdk"),
    ("csharp", "sdk", "ef"),
    ("csharp", "ef", "sdk"),
    ("sdk", "csharp", "ef"),
    ("ef", "sdk", "csharp"),
)
METRICS = (
    "p99ScheduledUs",
    "p99Us",
    "p99LagUs",
    "readScheduledP99Us",
    "typicalSecondUs",
    "committedP99Us",
    "stockoutP99Us",
    "windowCallsPerSecond",
    "cpuUsPerCall",
    "bytesPerCall",
    "pauseNs",
)

WINDOW_FIELDS = (
    *METRICS,
    "keptPace",
    "unfinished",
    "unlaunched",
    "placed",
    "rejected",
    "reads",
    "orderSecondsUs",
    "readSecondsUs",
    "slowestBySecond",
    "slowestMeanLaunchUs",
    "slowestMeanCallUs",
)


def second(target):
    """Assign the few trailing offsets of the final buyer group to its final bin."""
    return min(order_saturation.SECONDS - 1, target // 1_000_000_000)


def details(row):
    """Locate bursts and split the same slow orders into pre-launch and in-call time."""
    if (
        type(row["pauseNs"]) is not int
        or not 0 <= row["pauseNs"] <= row["elapsed"]
        or row["commands"] is not None
    ):
        raise ValueError("Unexpected pauses or command tracing in crossover")
    bins = [[] for _ in range(order_saturation.SECONDS)]
    read_bins = [[] for _ in bins]
    outcomes = {True: [], False: []}
    orders = []
    for target, start, ticks, placed in zip(
        row["targets"], row["starts"], row["ticks"], row["placed"], strict=True
    ):
        lag = start - target
        duration = lag + ticks
        index = second(target)
        bins[index].append(duration)
        outcomes[placed].append(duration)
        orders.append((duration, index, lag, ticks))
    reads = row["reads"]
    for target, start, ticks in zip(
        reads["targets"], reads["starts"], reads["ticks"], strict=True
    ):
        read_bins[second(target)].append(start - target + ticks)
    if not all(bins) or not all(read_bins) or not all(outcomes.values()):
        raise ValueError("Incomplete crossover time series")
    seconds = [percentile(values) / 1000 for values in bins]
    # Use exactly the slowest one percent, preserving input order on ties.
    tail = sorted(orders, key=lambda item: -item[0])[: len(orders) // 100]
    counts = [0] * len(bins)
    for _, index, _, _ in tail:
        counts[index] += 1
    return {
        "pauseNs": row["pauseNs"],
        "committedP99Us": percentile(outcomes[True]) / 1000,
        "stockoutP99Us": percentile(outcomes[False]) / 1000,
        "typicalSecondUs": median(seconds),
        "orderSecondsUs": seconds,
        "readSecondsUs": [percentile(values) / 1000 for values in read_bins],
        "slowestBySecond": counts,
        "slowestMeanLaunchUs": sum(lag for _, _, lag, _ in tail) / (1000 * len(tail)),
        "slowestMeanCallUs": sum(ticks for _, _, _, ticks in tail) / (1000 * len(tail)),
    }


def paired(windows, metric, *, passes=2, candidate="sdk", baseline="csharp"):
    """Compare matched windows and collapse both orders per database before the sign test."""
    left = [window[candidate][metric] for window in windows]
    right = [window[baseline][metric] for window in windows]
    result = compare(left, right)
    # Use the two-pass geometric mean so an order effect and its reciprocal cancel.
    if passes == 1:
        ratios = [a / b for a, b in zip(left, right, strict=True)]
    elif passes == 2 and len(windows) % 2 == 0:
        ratios = [
            sqrt((left[i] * left[i + 1]) / (right[i] * right[i + 1]))
            for i in range(0, len(windows), 2)
        ]
    else:
        raise ValueError("Incomplete paired database passes")
    lower = sum(value < 1 for value in ratios)
    higher = sum(value > 1 for value in ratios)
    n = lower + higher
    result.update(
        databaseRatios=ratios,
        medianDatabaseRatio=median(ratios),
        pairedDelta=median(x - y for x, y in zip(left, right, strict=True)),
        signTestTwoSided=min(
            1, 2 * sum(comb(n, k) for k in range(min(lower, higher) + 1)) / 2**n
        ),
    )
    return result


def summary(trials, study, *, sustained=False):
    """Verify fresh fixtures, opposite orders, individual clocks, outcomes and wire profiles."""
    (case,) = study.two_line.rates
    resources = {}
    windows = []
    warm_count = 8192 if sustained else 128
    profiles = [{}] if sustained else [{}, {}]
    for index, ((name, data), lead) in enumerate(zip(trials, LEADS, strict=True)):
        if data["trial"] != index or data["strategies"] != study.strategies:
            raise ValueError("Crossover trial mismatch")
        resources[name] = order_isolation.verified(data["resources"], quiet=True)
        orders = (lead,) if sustained else (lead, lead[::-1])
        for position, (block, order) in enumerate(
            zip(data["blocks"], orders, strict=True)
        ):
            reverse = (index >= 3) != bool(position)
            order_pool.verify_block(block, "plain12")
            if (
                block["reverse"] is not reverse
                or tuple(r["arm"] for r in block["samples"]) != order
            ):
                raise ValueError("Unexpected crossover arm order")
            ((observed, batch),) = order_width.checked(
                block,
                index,
                study,
                pool=12,
                reverse=reverse,
                warm_count=warm_count,
                diagnostic=details,
            )
            if observed != case:
                raise ValueError("Unexpected crossover load")
            windows.append(
                {
                    "database": name,
                    "order": list(order),
                    **{
                        arm: {k: stats[k] for k in WINDOW_FIELDS}
                        for arm, stats in batch.items()
                    },
                }
            )
            del block["samples"]
            profiles[position][name] = block
    return {
        "sdk": study.revision,
        "ordersPerWarmup": warm_count,
        "resources": resources,
        "windows": windows,
        "wire": [order_width.profile(group, study) for group in profiles],
        "sdkVsNpgsql": {
            key: paired(windows, key, passes=len(profiles))
            for key in (
                "p99ScheduledUs",
                "p99Us",
                "readScheduledP99Us",
                "typicalSecondUs",
                "committedP99Us",
                "stockoutP99Us",
            )
        },
        "arms": {
            arm: {
                "passes": sum(w[arm]["keptPace"] for w in windows),
                "medians": {
                    key: median(w[arm][key] for w in windows) for key in METRICS
                },
                **{
                    key: sum(w[arm][key] for w in windows)
                    for key in ("placed", "rejected", "reads")
                },
            }
            for arm in study.strategies
        },
    }


def basket_latencies(row):
    """Keep original deadlines for the combined p99 and for each order width."""
    if row["commands"] is not None or not 0 <= row["pauseNs"] <= row["elapsed"]:
        raise ValueError("Unexpected tracing or invalid GC pause")
    sizes = {}
    elapsed = []
    for target, start, ticks, keys in zip(
        row["targets"], row["starts"], row["ticks"], row["keys"], strict=True
    ):
        latency = start - target + ticks
        sizes.setdefault(str(len(keys)), []).append(latency)
        elapsed.append(latency)
    reads = row["reads"]
    elapsed.extend(
        start - target + ticks
        for start, target, ticks in zip(
            reads["starts"], reads["targets"], reads["ticks"], strict=True
        )
    )
    return {
        "mixedP99Us": percentile(elapsed) / 1000,
        "orderP99ByWidthUs": {k: percentile(v) / 1000 for k, v in sizes.items()},
    }


def foreach_case(windows, arms):
    """Pair equal offers within each fresh database. Report pace separately from speed."""
    metrics = (
        "windowCallsPerSecond",
        "callsPerSecond",
        "ordersPerSecond",
        "mixedP99Us",
        "p99ScheduledUs",
        "readScheduledP99Us",
        "cpuUsPerCall",
        "bytesPerCall",
    )
    comparisons = {}
    for key in metrics:
        stats = paired(windows, key, passes=1, candidate="foreach", baseline="fixed")
        stats["lower"] = stats.pop("faster")
        stats["higher"] = sum(r > 1 for r in stats["databaseRatios"])
        comparisons[key] = stats
    return {
        "windows": windows,
        "foreachVsFixed": comparisons,
        "arms": {
            arm: {
                "passes": sum(w[arm]["keptPace"] for w in windows),
                "medians": {
                    key: median(w[arm][key] for w in windows)
                    for key in (*metrics, "unfinished", "drainMs")
                },
                "orderP99ByWidthUs": {
                    width: median(w[arm]["orderP99ByWidthUs"][width] for w in windows)
                    for width in windows[0][arm]["bySize"]
                },
            }
            for arm in arms
        },
    }


def foreach_summary(trials, study):
    """Verify both rate and process rotations, outcomes, clocks and PostgreSQL exchanges."""
    resources = {}
    profiles = {}
    cases = {key: [] for key in study.two_line.rates}
    totals = {"reads": 0, "placed": 0, "rejected": 0}
    warm_count = 8192
    for index, (name, data) in enumerate(trials):
        if data["trial"] != index or data["strategies"] != study.strategies:
            raise ValueError("Variable basket trial mismatch")
        resources[name] = order_isolation.verified(data["resources"], quiet=True)
        (block,) = data["blocks"]
        reverse = index % 4 >= 2
        if block["reverse"] is not reverse:
            raise ValueError("Unexpected process rotation")
        order_pool.verify_block(block, "plain12")
        for case, batch in order_width.checked(
            block,
            index,
            study,
            pool=12,
            reverse=reverse,
            warm_count=warm_count,
            diagnostic=basket_latencies,
        ):
            for stats in batch.values():
                # These per-attempt ratios include the nine reads. Keep only
                # the cost per mixed call to avoid attributing reads to orders.
                del stats["bytes"], stats["cpuUs"]
                for key in totals:
                    totals[key] += stats[key]
            cases[case].append({"database": name, "order": list(batch), **batch})
        del block["samples"]
        profiles[name] = block
    return {
        "sdk": study.revision,
        "ordersPerWarmup": warm_count,
        "seconds": order_saturation.SECONDS,
        "resources": resources,
        "wire": order_width.profile(profiles, study),
        "attempts": totals["placed"] + totals["rejected"],
        **totals,
        "cases": {k: foreach_case(v, study.strategies) for k, v in cases.items()},
    }
