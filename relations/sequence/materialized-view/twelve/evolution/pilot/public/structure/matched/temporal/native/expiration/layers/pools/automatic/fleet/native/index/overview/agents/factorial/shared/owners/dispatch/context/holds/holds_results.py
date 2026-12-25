"""Extend the original dispatch accounting with stage 26 changes in the inherited source."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
import dispatch_results
import factorial_results
from holds27 import HERE, IDS, prior, schedule


def summary():
    """Add the signed change from each exact stage 26 parent to both net line figures."""
    with patch.object(dispatch_results, "HERE", HERE):
        data = dispatch_results.summary()
    parents = {(p["trial"], p["repeat"]): p for p in read_json(prior.HERE / "summary.json")["pairs"]}
    for pair in data["pairs"]:
        previous = parents[pair["trial"], pair["repeat"]]
        for arm, totals in data["totals"].items():
            cell = pair[arm]
            if previous[arm]["inheritedLines"] != cell["inheritedLines"]:
                raise ValueError("Mismatched stage 25 parent")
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
        dump(HERE / "measurements.json", dispatch_results.measurements(root))
    dump(HERE / "summary.json", summary())
