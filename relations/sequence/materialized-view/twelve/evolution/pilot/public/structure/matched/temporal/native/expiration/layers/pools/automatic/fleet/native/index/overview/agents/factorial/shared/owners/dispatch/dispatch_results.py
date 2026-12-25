"""Reuse stage 25 effort and cache accounting, extending scope by one generation."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
import factorial_results
import sharing_results
from dispatch26 import HERE, IDS, prior, schedule


def measurements(root):
    """Keep all three warmed intervals tied to the same successful checkpoint."""
    with patch.object(sharing_results, "HERE", HERE), patch.object(sharing_results, "IDS", IDS):
        rows = sharing_results.measurements(root)
    for row in rows:
        path = root / row["phase"] / "grades" / row["name"] / "runtime.log"
        row["twoReportBytes"] = row["allocatedBytes"]
        row["allocatedBytes"] = read_json(path)["bytes26"]
    return rows


def summary():
    """Carry forward net stage 25 additions beyond the original stage 24 baseline."""
    with patch.object(sharing_results, "HERE", HERE):
        data = sharing_results.summary()
    parents = {(p["trial"], p["repeat"]): p for p in read_json(prior.HERE / "summary.json")["pairs"]}
    for pair in data["pairs"]:
        previous = parents[pair["trial"], pair["repeat"]]
        for arm, totals in data["totals"].items():
            cell = pair[arm]
            if previous[arm]["inheritedLines"] != cell["inheritedLines"]:
                raise ValueError("Mismatched stage 24 parent")
            delta = previous[arm]["added"] - previous[arm]["removed"]
            for key in ("inheritedLines", "cumulativeLines"):
                cell[key] += delta
                totals[key] += delta
    return data


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (patch.object(context_results, "schedule", schedule),
          patch.object(context_results, "receipt", factorial_results.receipt),
          patch.object(prior.context, "INDEX", prior.INDEX)):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", factorial_results.initial_usage(root))
    dump(HERE / "measurements.json", measurements(root))
    dump(HERE / "summary.json", summary())
