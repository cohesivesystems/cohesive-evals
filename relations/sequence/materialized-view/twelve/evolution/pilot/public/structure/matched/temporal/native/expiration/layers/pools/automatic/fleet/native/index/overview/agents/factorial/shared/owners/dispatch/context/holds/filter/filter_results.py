"""Run the archived stage 27 accounting with the new instruction digest and result directory."""
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump
import context_results
import dispatch_results
import factorial_results
import holds_results
from filter_study import HERE, INDEX, context, schedule
from holds27 import IDS


def summary():
    """Reconcile each change against the same stage 26 starter and its earlier ancestors."""
    with patch.object(holds_results, "HERE", HERE):
        return holds_results.summary()


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with (patch.object(context_results, "schedule", schedule),
          patch.object(context_results, "receipt", factorial_results.receipt),
          patch.object(context, "INDEX", INDEX)):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", factorial_results.initial_usage(root))
    with patch.object(dispatch_results, "HERE", HERE), patch.object(dispatch_results, "IDS", IDS):
        dump(HERE / "measurements.json", dispatch_results.measurements(root))
    dump(HERE / "summary.json", summary())
