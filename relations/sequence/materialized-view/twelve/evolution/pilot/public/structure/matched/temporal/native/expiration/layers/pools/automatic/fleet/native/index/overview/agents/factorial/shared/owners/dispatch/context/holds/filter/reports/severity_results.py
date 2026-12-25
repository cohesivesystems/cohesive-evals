"""Extend the original dispatch accounting with stage 27 changes in the inherited source."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
import dispatch_results
import factorial_results
import holds_results
from severity28 import HERE, IDS, prior, schedule


def summary():
    """Add the signed change from each exact stage 27 parent to both net line figures."""
    with patch.object(holds_results, "HERE", HERE):
        data = holds_results.summary()
    parents = {(p["trial"], p["repeat"]): p for p in read_json(prior.HERE / "summary.json")["pairs"]}
    for pair in data["pairs"]:
        previous = parents[pair["trial"], pair["repeat"]]
        for arm, totals in data["totals"].items():
            cell = pair[arm]
            if previous[arm]["inheritedLines"] != cell["inheritedLines"]:
                raise ValueError("Mismatched stage 26 parent")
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
    with patch.object(dispatch_results, "HERE", HERE), patch.object(dispatch_results, "IDS", IDS):
        rows = dispatch_results.measurements(root)
    for row in rows:
        log = root / row["phase"] / "grades" / row["name"] / "runtime.log"
        row["threeReportBytes"] = row["allocatedBytes"]
        row["allocatedBytes"] = read_json(log)["bytes28"]
    dump(HERE / "measurements.json", rows)
    dump(HERE / "summary.json", summary())
