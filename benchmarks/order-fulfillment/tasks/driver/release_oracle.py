"""Compatibility imports for standalone fulfillment pilots using the Python reference."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.release import Order, explore
from cohesive_evals.oracles.protocol import transition


def step(order, command, quantity=None):
    """Label a sequence step through the same backend as the HTTP grader."""
    return transition("partial-release", order, command, quantity)
