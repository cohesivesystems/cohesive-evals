"""Adapt the standalone fulfillment grader to the shared JSON oracle."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.queries import assess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ranked"))
