"""Reconcile the repeat with stage 25 accounting and measure native API presence."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
import factorial_results
import sharing_results
from owner_study import HERE, INDEX, context, schedule


def adoption():
    """Record source markers separately from the independent correctness verdicts."""
    rows = []
    for slot in schedule():
        if slot["arm"] != "Cohesive":
            continue
        row = dict(name=slot["name"])
        for phase in ("draft", "final"):
            path = HERE / "results" / f"{slot['name']}-{phase}.cs"
            source = path.read_text()
            row[phase] = dict(owners="CountOwners(" in source,
                              threshold="CountDistinctByOwnerThreshold" in source)
        rows.append(row)
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (patch.object(context_results, "schedule", schedule),
          patch.object(context_results, "receipt", factorial_results.receipt),
          patch.object(context, "INDEX", INDEX)):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", factorial_results.initial_usage(root))
    with patch.object(sharing_results, "HERE", HERE):
        dump(HERE / "measurements.json", sharing_results.measurements(root))
        dump(HERE / "summary.json", sharing_results.summary())
    dump(HERE / "adoption.json", adoption())
