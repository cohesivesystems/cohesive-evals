"""Replay point reads interleaved with overlapping two-SKU order placements."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import accumulate, permutations
from operator import itemgetter
from statistics import median
from struct import Struct
from typing import NamedTuple

from cohesive_evals import order_fairness, order_multi
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.load import percentile

READ_METRICS = ("readP50Us", "readP99Us", "readScheduledP99Us", "readLagP99Us")


def epoch(group, rate):
    """Return the group deadline for a fixed spacing or the 80-call saturation mix."""
    if rate is None:
        return group * 12_000_000
    return group * 80_000_000_000 // rate


def plan(trial, round_index, load, attempts=matrix.COUNT, rate=None):
    """Rebuild each added block of eight reads per SKU pair in driver input order."""
    for block in range(load):
        for group in range(attempts // 8):
            for lane in range(8):
                offset = order_fairness.draw(
                    trial, round_index, group, "read", 8 * block + lane, 12_000_000
                )
                yield (
                    f"sku{14 * attempts + 2 * group + lane % 2}",
                    epoch(group, rate) + offset,
                )


def constrain(stock, key, start, end, bounds):
    """Narrow possible commit times for both unit sales from a point-read interval."""
    if not isinstance(stock, dict) or set(stock) != {
        "Id",
        "Tenant",
        "Revision",
        "Available",
    }:
        raise ValueError("Missing stock snapshot")
    revision = stock["Revision"]
    if (
        stock["Id"] != key
        or stock["Tenant"] != "local"
        or type(revision) is not int
        or type(stock["Available"]) is not int
        or stock["Available"] != 2 - revision
        or not 0 <= revision <= 2
    ):
        raise ValueError("Wrong stock key, tenant or balance")
    constrain_revision(revision, start, end, bounds[key])


def constrain_revision(revision, start, end, intervals):
    """Apply one verified stock version to the possible commit intervals for its SKU."""
    if type(revision) is not int or not 0 <= revision <= 2:
        raise ValueError("Invalid stock revision")
    # Revision r requires the first r sales to be visible by the response.
    # Later sales must still be possible when the read begins.
    for rank, interval in enumerate(intervals, 1):
        if rank <= revision:
            interval[1] = min(interval[1], end)
        else:
            interval[0] = max(interval[0], start)


def possible(order, bounds):
    """Fit a candidate commit order into call intervals and all observed revisions."""
    sold = Counter()
    earliest = 0
    for start, end, keys in order:
        earliest = max(earliest, start)
        latest = end
        for key in keys:
            lower, upper = bounds[key][sold[key]]
            sold[key] += 1
            earliest = max(earliest, lower)
            latest = min(latest, upper)
        # A two-item order needs one common instant for both inventory changes.
        if earliest >= latest:
            return False
    return True


def check_commits(row, bounds):
    """Try at most 4! successful commit orders per independent eight-buyer group."""
    for start in range(0, len(row["placed"]), 8):
        winners = []
        for i in range(start, start + 8):
            if row["placed"][i]:
                sent = row["starts"][i]
                keys = tuple(k for k in row["keys"][i] if k in bounds)
                winners.append((sent, sent + row["ticks"][i], keys))
        if not any(possible(order, bounds) for order in permutations(winners)):
            raise ValueError("No atomic order fits stock snapshots and write clocks")


class ReadPlan(NamedTuple):
    """Bind each ordered list of read keys and deadlines to its native digest."""

    schedule: list[tuple[str, int]]
    digest: str


def compact_plan(trial, round_index, attempts, rate):
    """Recreate the stable launch order and driver digest once for all three readers."""
    schedule = sorted(plan(trial, round_index, 9, attempts, rate), key=itemgetter(1))
    digest = sha256()
    pair = Struct("<iq")
    for sku, target in schedule:
        digest.update(pair.pack(int(sku[3:]), target))
    return ReadPlan(schedule, digest.hexdigest())


def expand_reads(reads, compact):
    """Restore absolute read clocks, rejecting missing samples or a different request stream."""
    schedule, digest = compact
    if reads["plan"] != digest or any(
        not isinstance(reads[key], list) or len(reads[key]) != len(schedule)
        for key in ("deltas", "durations", "revisions")
    ):
        raise ValueError("Mismatched compact read plan or sample count")
    if any(type(delta) is not int or delta < 0 for delta in reads["deltas"]):
        raise ValueError("Invalid read start delta")
    return {
        "starts": list(accumulate(reads["deltas"])),
        "ticks": reads["durations"],
        "targets": [target for _, target in schedule],
        "rows": reads["revisions"],
    }


def checked_reads(row, trial, round_index, *, schedule=None):
    """Verify merged dispatch order, individual stock snapshots and read response times."""
    reads = row["reads"]
    attempts = len(row["placed"])
    rate = order_multi.ALL_RATES.get(row["scenario"])
    load = 9 if rate else order_multi.READ_LOADS[row["scenario"]]
    count = attempts * load
    if any(
        not isinstance(reads[k], list) or len(reads[k]) != count
        for k in ("starts", "targets", "ticks", "rows")
    ):
        raise ValueError("Incomplete stock reads")
    if not count:
        return {"reads": 0}
    writes = defaultdict(list)
    for placed, keys, start, ticks in zip(
        row["placed"], row["keys"], row["starts"], row["ticks"], strict=True
    ):
        if placed:
            for key in keys:
                writes[key].append((start, start + ticks))
    starts = row["starts"] + reads["starts"]
    targets = row["targets"] + reads["targets"]
    if any(type(t) is not int for t in starts + targets + reads["ticks"]):
        raise ValueError("Invalid read clock")
    order = sorted(range(len(targets)), key=targets.__getitem__)
    if [starts[i] for i in order] != sorted(starts):
        raise ValueError("Invalid mixed launch order")
    compact = schedule is not None
    if not compact:
        schedule = list(plan(trial, round_index, load, attempts, rate))
    versions = Counter()
    bounds = {
        key: [[0, row["elapsed"]], [0, row["elapsed"]]]
        for key in {sku for sku, _ in schedule}
    }
    lag = []
    scheduled = []
    overlapping = 0
    for index in order:
        i = index - attempts
        if i < 0:
            continue
        key, target = schedule[i]
        start = reads["starts"][i]
        end = start + reads["ticks"][i]
        if reads["targets"][i] != target or not target <= start < end <= row["elapsed"]:
            raise ValueError("Incorrect read deadline or duration")
        stock = reads["rows"][i]
        if compact:
            # The pinned driver checks key, tenant and balance before retaining the version.
            constrain_revision(stock, start, end, bounds[key])
            versions[stock] += 1
        else:
            constrain(stock, key, start, end, bounds)
            versions[stock["Revision"]] += 1
        overlapping += any(
            sent < end and finish > start for sent, finish in writes[key]
        )
        lag.append(start - target)
        scheduled.append(end - target)
    check_commits(row, bounds)
    return {
        "reads": count,
        "versions": [versions[i] for i in range(3)],
        "overlap": overlapping,
        "readP50Us": median(reads["ticks"]) / 1000,
        "readP99Us": percentile(reads["ticks"]) / 1000,
        "readScheduledP99Us": percentile(scheduled) / 1000,
        "readLagP99Us": percentile(lag) / 1000,
    }


def totals(samples):
    """Count reads by observed revision and retain trial-level timing variation."""
    count = sum(s["reads"] for s in samples)
    if not count:
        return {"reads": 0}
    return {
        "reads": count,
        "versions": [sum(s["versions"][i] for s in samples) for i in range(3)],
        "overlap": sum(s["overlap"] for s in samples),
        "readTrials": [
            {
                key: median(s[key] for s in samples[i : i + matrix.ROUNDS])
                for key in READ_METRICS
            }
            for i in range(0, len(samples), matrix.ROUNDS)
        ],
    }
