"""Measure capacity under open-loop orders and inventory point reads."""

from statistics import median

ATTEMPTS = 2048
ROUNDS = 2
MIN_PASSES = 5
MAX_BACKLOG_PERCENT = 2


def rate_index(trial, round_index, step, cases):
    """Reverse the second sweep and rotate the starting point between databases."""
    direction = step if round_index == 0 else cases - 1 - step
    return (3 * trial + direction) % cases


def pressure(row, rate):
    """Count arrivals, launches and completions separately, including delayed submissions."""
    reads = row["reads"]
    targets = row["targets"] + reads["targets"]
    starts = row["starts"] + reads["starts"]
    ticks = row["ticks"] + reads["ticks"]
    ends = [start + t for start, t in zip(starts, ticks, strict=True)]
    count = len(targets)
    cutoff = max(targets)
    # Use actual deadlines for the denominator. Buyers keep their original
    # within-group offsets as the group spacing shrinks.
    duration = count * 1_000_000_000 // rate
    low, high = duration // 10, duration * 9 // 10
    arrivals = sum(low <= t < high for t in targets)
    completed = sum(low <= t < high for t in ends)
    if not arrivals:
        raise ValueError("Empty saturation window")
    unfinished = sum(t > cutoff for t in ends)
    unlaunched = sum(t > cutoff for t in starts)
    kept = (
        completed * 100 >= arrivals * (100 - MAX_BACKLOG_PERCENT)
        and unfinished * 100 <= count * MAX_BACKLOG_PERCENT
    )
    return {
        "keptPace": kept,
        "windowArrivals": arrivals,
        "windowCompletions": completed,
        "windowCallsPerSecond": completed * 1_000_000_000 / (high - low),
        "callsPerSecond": count * 1_000_000_000 / row["elapsed"],
        "unfinished": unfinished,
        "unlaunched": unlaunched,
        "inFlight": unfinished - unlaunched,
        "drainMs": (max(ends) - cutoff) / 1_000_000,
    }


def summary(rows, study):
    """Keep every pass and failure visible and report the highest contiguous passing rate."""
    report = {
        "sdk": study.revision,
        "attempts": 0,
        "reads": 0,
        "placed": 0,
        "rejected": 0,
        "overlap": 0,
        "requiredPasses": MIN_PASSES,
        "maxBacklogPercent": MAX_BACKLOG_PERCENT,
        "cases": {},
    }
    for name, rate in study.two_line.rates.items():
        case = {}
        for arm in study.strategies:
            samples = [batch[arm] for batch in rows[name]]
            if len(samples) != 6:
                raise ValueError("Expected all six implementation permutations")
            for key in ("placed", "rejected", "reads", "overlap"):
                report[key] += sum(s[key] for s in samples)
            passes = sum(s["keptPace"] for s in samples)
            metrics = (
                "windowCallsPerSecond",
                "callsPerSecond",
                "unfinished",
                "unlaunched",
                "inFlight",
                "drainMs",
                "p99ScheduledUs",
                "readScheduledP99Us",
                "p99LagUs",
                "readLagP99Us",
                "p99Us",
                "readP99Us",
                "ordersPerSecond",
                "linesPerSecond",
            )
            case[arm] = {
                "passes": passes,
                "medians": {k: median(s[k] for s in samples) for k in metrics},
                "runs": [
                    {
                        k: s[k]
                        for k in (
                            *metrics,
                            "windowArrivals",
                            "windowCompletions",
                            "keptPace",
                            "placed",
                            "lines",
                            "overlap",
                        )
                    }
                    for s in samples
                ],
            }
        report["cases"][str(rate)] = case
    report["attempts"] = report["placed"] + report["rejected"]
    report["highestPassingCallsPerSecond"] = {}
    for arm in study.strategies:
        highest = None
        for rate in study.two_line.rates.values():
            if report["cases"][str(rate)][arm]["passes"] < MIN_PASSES:
                break
            highest = rate
        report["highestPassingCallsPerSecond"][arm] = highest
    return report
