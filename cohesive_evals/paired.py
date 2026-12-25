"""Compute paired batch comparisons and per-request process costs from raw samples."""

from statistics import mean, median

TRIALS = ("first", "second", "third")


def runtime_schedule(count):
    """Reverse the two process launches on alternate pairs to balance startup order."""
    for i in range(count):
        yield ("candidate", "baseline") if i % 2 else ("baseline", "candidate")


def compare(batches, baseline):
    """Return the median ratio of paired batch medians and the number of faster batches."""
    ratios = [new / old for new, old in zip(batches, baseline, strict=True)]
    return {
        "pairedRatio": median(ratios),
        "faster": sum(r < 1 for r in ratios),
        "pairs": len(ratios),
    }


def summarize(samples, count):
    """Return aggregate CPU and allocations per request and mean batch median latency."""
    if any(
        len(s["ns"]) != count
        or min(s["ns"]) <= 0
        or min(s["ticks"], s["allocated"]) <= 0
        for s in samples
    ):
        raise ValueError("Invalid batch")
    return {
        "cpuUs": mean(s["ticks"] for s in samples) / (10 * count),
        "allocatedBytes": mean(s["allocated"] for s in samples) / count,
        "meanMedianUs": mean(median(s["ns"]) for s in samples) / 1000,
    }


def metrics(records, label, key, include_range, *, count):
    """Preserve the historical mean and add a robust latency estimate for the new trials."""
    batches = [s for s in records if (s["label"], s["key"]) == (label, key)]
    result = summarize(batches, count)
    if include_range:
        times = batch_medians(batches, label, key)
        result.update(
            medianBatchUs=median(times), minBatchUs=min(times), maxBatchUs=max(times)
        )
    return result


def batch_medians(samples, label, key, *, batches=None, count=None):
    """Validate a reader's batch sizes and return microsecond medians in run order."""
    selected = [
        sample["ns"]
        for sample in samples
        if (sample["label"], sample["key"]) == (label, key)
    ]
    if not selected or (batches is not None and len(selected) != batches):
        raise ValueError(f"Missing or extra batches for {label}/{key}")
    if any(
        not ns or min(ns) <= 0 or (count is not None and len(ns) != count)
        for ns in selected
    ):
        raise ValueError(f"Invalid samples for {label}/{key}")
    return [median(ns) / 1000 for ns in selected]


def paired_summary(row, candidate, comparisons):
    """Report per-reader latency and named comparisons within matching rounds."""
    return {
        "medianBatchUs": {label: median(values) for label, values in row.items()},
        **{
            name: compare(row[candidate], row[control])
            for name, control in comparisons.items()
        },
    }
