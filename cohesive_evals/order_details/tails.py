"""Measure extreme HTTP latency and bound simultaneous stalls without inventing timestamps."""

import gzip
import json
from itertools import pairwise
from math import ceil
from statistics import median

from cohesive_evals.order_details import dispatch, load


def worker_overlap(batch):
    """Lower-bound common time inside each worker's longest request, in ticks."""
    starts = []
    ends = []
    clients = batch["concurrency"]
    for i in range(clients):
        # Workers issue sequential requests in strided slots. All time outside
        # the recorded calls might precede or follow the longest call.
        times = batch["ticks"][i::clients]
        slack = batch["elapsed"] - sum(times)
        if slack < 0:
            raise ValueError("Worker durations exceed batch time")
        longest = max(times)
        prefix = sum(times[: times.index(longest)])
        starts.append(prefix + slack)
        ends.append(prefix + longest)
    return max(0, min(ends) - max(starts))


def latency(trials, study):
    """Pool valid client durations separately from paired round estimates."""
    result = {}
    paired = {}
    for label in study.labels:
        times = []
        p99 = []
        overlaps = {}
        for trial, data in trials.items():
            scale = 1e6 / data["frequency"]
            batches = [b for b in data["observations"] if b["label"] == label]
            for number, batch in enumerate(batches, 1):
                metrics = load.metrics(
                    batch, data["frequency"], study.load, timing_only=True
                )
                p99.append(metrics["p99Us"])
                times.extend(t * scale for t in batch["ticks"])
                overlap = worker_overlap(batch) * scale
                if overlap >= 5000:
                    overlaps[f"{trial}/{number}"] = overlap
        times.sort()
        paired[label] = p99
        result[label] = {
            "requests": len(times),
            "over10ms": sum(v > 10000 for v in times),
            "medianBatchP99Us": median(p99),
            "commonOverlapLowerBoundUs": overlaps,
            "pooledUs": {
                str(q): times[ceil(len(times) * q / 100) - 1]
                for q in (99, 99.9, 99.95, 99.99)
            },
        }
    for label, values in paired.items():
        if label != study.candidate:
            ratios = [
                a / b for a, b in zip(paired[study.candidate], values, strict=True)
            ]
            result[label]["candidateP99Ratio"] = median(ratios)
            result[label]["candidateWins"] = sum(r < 1 for r in ratios)
    return result


def historical(folder, original_trials, hosts, study):
    """Keep legacy client-only attempts separate from fully attested native trials."""
    trials = dict(original_trials)
    original = latency(trials, study)
    for path in sorted((folder / "rejected").glob("*.json.gz")):
        with gzip.open(path, "rt") as stream:
            data = json.load(stream)
        # These files predate persistence of launcher metadata on counter
        # failure. Validate everything the client recorded, never synthesize it.
        load.validate_observations(data, hosts, study.load)
        trials[f"excluded/{path.name.split('.')[0]}"] = data
    return {"published": original, "includingExcluded": latency(trials, study)}


def gaps(beats, batch, minimum):
    """Find long off-pool sampling gaps with no recorded GC pause, on the batch clock."""
    origin = batch["origin"]
    elapsed = batch["elapsed"]
    if (
        len(beats) < 2
        or beats[0]["at"] >= origin + elapsed
        or beats[-1]["at"] <= origin
    ):
        raise ValueError("Missing heartbeat coverage")
    for a, b in pairwise(beats):
        if a["at"] >= b["at"] or not 0 <= a["pause"] <= b["pause"]:
            raise ValueError("Invalid heartbeat order or pause counter")
        start = max(0, a["at"] - origin)
        end = min(elapsed, b["at"] - origin)
        if end - start >= minimum and a["pause"] == b["pause"]:
            yield start, end


def matches(point, windows, minimum, offsets=(0,)):
    """Require a continuous minimum overlap with one window, optionally shifted."""
    start = point.stage.start
    end = start + point.total
    return any(
        min(end, b + shift) - max(start, a + shift) >= minimum
        for a, b in windows
        for shift in offsets
    )


def heartbeat(batch, frequency):
    """Count long requests intersecting both quiet threads and a half-batch control."""
    minimum = ceil(frequency / 200)
    client = list(gaps(batch["clientBeats"], batch, minimum))
    server = list(gaps(batch["end"]["serverBeats"], batch, minimum))
    shared = [
        (max(a, c), min(b, d))
        for a, b in client
        for c, d in server
        if min(b, d) - max(a, c) >= minimum
    ]
    elapsed = batch["elapsed"]
    half = elapsed // 2
    slow = [p for p in dispatch.samples(batch) if p.total * 100 > frequency]
    # Worker timelines are sequential. If this many long requests cover
    # the entire window, every client was waiting at once.
    all_waiting = [
        b - a
        for a, b in shared
        if sum(p.stage.start <= a and p.stage.start + p.total >= b for p in slow)
        == batch["concurrency"]
    ]
    return {
        "longestAllWaitingUs": max(all_waiting, default=0) * 1e6 / frequency,
        "over10ms": len(slow),
        "client": sum(matches(p, client, minimum) for p in slow),
        "server": sum(matches(p, server, minimum) for p in slow),
        "both": sum(matches(p, shared, minimum) for p in slow),
        "shifted": sum(
            matches(p, shared, minimum, (half, half - elapsed)) for p in slow
        ),
        "longestSharedUs": max((b - a for a, b in shared), default=0) * 1e6 / frequency,
        "serverGc1ms": sum(p.stage.server_gc >= 10000 for p in slow),
        "clientGc1ms": sum(p.stage.client_gc >= 10000 for p in slow),
    }


def monitors(trials, study):
    """Retain per-batch overlap counts, including controls and quiet batches."""
    results = {}
    for name, data in trials.items():
        rows = {label: [] for label in study.labels}
        for batch in data["observations"]:
            dispatch.check_batch(batch, study, version=2)
            rows[batch["label"]].append(heartbeat(batch, data["frequency"]))
        results[name] = rows
    return results
