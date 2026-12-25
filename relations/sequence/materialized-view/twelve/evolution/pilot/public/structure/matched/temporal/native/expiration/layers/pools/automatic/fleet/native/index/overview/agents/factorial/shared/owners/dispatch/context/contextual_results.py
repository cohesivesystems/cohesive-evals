"""Measure contextual API presence alongside the frozen stage 26 evidence."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump
import context_results
import dispatch_results
import factorial_results
from contextual_study import HERE, INDEX, context, schedule


def adoption():
    """Record markers for each feature separately so partial use remains visible."""
    rows = []
    for slot in schedule():
        if slot["arm"] != "Cohesive":
            continue
        row = dict(name=slot["name"])
        for phase in ("draft", "final"):
            path = HERE / "results" / f"{slot['name']}-{phase}.cs"
            source = path.read_text()
            row[phase] = dict(context="WithContext<" in source, ordering="GroupOrder<" in source)
        rows.append(row)
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (patch.object(context_results, "schedule", schedule),
          patch.object(context_results, "receipt", factorial_results.receipt),
          patch.object(context, "INDEX", INDEX)):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", factorial_results.initial_usage(root))
    with patch.object(dispatch_results, "HERE", HERE):
        dump(HERE / "measurements.json", dispatch_results.measurements(root))
        dump(HERE / "summary.json", dispatch_results.summary())
    dump(HERE / "adoption.json", adoption())
