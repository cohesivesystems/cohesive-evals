"""Measure capacity under open-loop orders and inventory point reads."""

from itertools import accumulate
from statistics import median

from cohesive_evals.order_multi import Schedule

ATTEMPTS = 2048
ROUNDS = 2
MIN_PASSES = 5
MAX_BACKLOG_PERCENT = 2
SECONDS = 16
HORIZON = 8192


def rate_index(trial, round_index, step, cases):
    """Reverse the second sweep and rotate the starting point between databases."""
    direction = step if round_index == 0 else cases - 1 - step
    return (3 * trial + direction) % cases


def check_horizon(row, targets, starts, ends):
    """Reject launches that bypass the oldest outstanding slot in the bounded driver."""
    if (
        row["horizon"] != HORIZON
        or type(row["stalls"]) is not int
        or not 0 <= row["stalls"] <= len(targets) - HORIZON
    ):
        raise ValueError("Unexpected saturation launch limit")
    launches = sorted(range(len(targets)), key=targets.__getitem__)
    if any(
        starts[launches[i]] < ends[launches[i - HORIZON]]
        for i in range(HORIZON, len(targets))
    ):
        raise ValueError("Driver exceeded outstanding launch limit")


def backlog(targets, ends):
    """Count scheduled calls still unfinished at each second, including unlaunched work."""
    changes = [0] * (SECONDS + 1)
    for target, end in zip(targets, ends, strict=True):
        changes[target // 1_000_000_000] += 1
        changes[min(SECONDS, end // 1_000_000_000)] -= 1
    return list(accumulate(changes[:-1]))


def pressure(row, rate, *, isolated=False):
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
    result = {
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
    if isolated:
        check_horizon(row, targets, starts, ends)
        result["backlogBySecond"] = backlog(targets, ends)
    return result


def summary(rows, study):
    """Keep every pass and failure visible and report the highest contiguous passing rate."""
    isolated = study.two_line == Schedule.ISOLATED
    required = 3 if isolated else MIN_PASSES
    report = {
        "sdk": study.revision,
        "attempts": 0,
        "reads": 0,
        "placed": 0,
        "rejected": 0,
        "overlap": 0,
        "requiredPasses": required,
        "maxBacklogPercent": MAX_BACKLOG_PERCENT,
        "cases": {},
    }
    if isolated:
        report.update(seconds=SECONDS, horizon=HORIZON)
    for name, rate in study.two_line.rates.items():
        case = {}
        for arm in study.strategies:
            samples = [batch[arm] for batch in rows[name]]
            if len(samples) != (3 if isolated else 6):
                raise ValueError("Incomplete saturation rotation")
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
            if isolated:
                metrics += ("stalls", "cpuUsPerCall", "bytesPerCall")
            case[arm] = {
                "passes": passes,
                "medians": {k: median(s[k] for s in samples) for k in metrics},
                "runs": [
                    {
                        k: s[k]
                        for k in (
                            *metrics,
                            *(("backlogBySecond",) if isolated else ()),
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
            if report["cases"][str(rate)][arm]["passes"] < required:
                break
            highest = rate
        report["highestPassingCallsPerSecond"][arm] = highest
    return report
