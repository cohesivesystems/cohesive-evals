"""Bind paired effort and usage to the exact graded sources and both allocation intervals."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
import factorial_results
import fleet_results
from sharing import HERE, IDS, schedule


def measurements(root):
    """Require matching driver verdicts and retain measured bytes only for successful checkpoints."""
    with patch.object(fleet_results, "HERE", HERE), patch.object(fleet_results, "IDS", IDS):
        rows = fleet_results.collect(root)
    for row in rows:
        path = root / row["phase"] / "grades" / row["name"] / "runtime.log"
        row["snapshotBytes"] = row.pop("allocatedBytes")
        row["snapshotTicks"] = row.pop("elapsedTicks")
        row["allocatedBytes"] = read_json(path)["bytes25"]
    return rows


def summary():
    """Summarize all sessions by arm with cache-weighted first and subsequent request counts."""
    with patch.object(fleet_results, "HERE", HERE):
        data = fleet_results.summarize()
    rows = read_json(HERE / "results/results.json")["runs"]
    first = read_json(HERE / "initial_usage.json")
    inputs = {arm: [] for arm in data["totals"]}
    pairs = {(p["trial"], p["repeat"]): p for p in data["pairs"]}
    for row, opening in zip(rows, first, strict=True):
        arm = row["arm"]
        counts = factorial_results.usage(row, opening)
        inputs[arm].append(counts)
        cell = pairs[row["trial"], row["repeat"]][arm]
        cell.update(counts, draft=row["draft"]["kind"], final=row["final"]["kind"])
    for arm, counts in inputs.items():
        cache = factorial_results.cache_totals(counts)
        for period, key in (("first", "firstOutput"), ("later", "laterOutput"), ("all", "output")):
            cache[period]["output"] = sum(c[key] for c in counts)
            cache[period]["charged"] = cache[period]["uncached"] + cache[period]["output"]
        data["totals"][arm]["cache"] = cache
    return data


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (patch.object(context_results, "schedule", schedule),
          patch.object(context_results, "receipt", factorial_results.receipt)):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", factorial_results.initial_usage(root))
    dump(HERE / "measurements.json", measurements(root))
    dump(HERE / "summary.json", summary())
