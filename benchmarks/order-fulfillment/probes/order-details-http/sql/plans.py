"""Replay captured Order Details SQL against independently seeded PGlite databases."""

from pathlib import Path

from cohesive_evals.order_details.plans import plans

if __name__ == "__main__":
    plans(Path.cwd())
