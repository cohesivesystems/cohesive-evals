"""Compatibility imports for standalone fulfillment pilots using the Python reference."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.remainder import Ledger, serial_outcomes
from cohesive_evals.oracles.protocol import transition


def apply(before, operation):
    """Compute the carried checkpoint from the selected cancellation backend."""
    return transition("remainder", before, operation)
