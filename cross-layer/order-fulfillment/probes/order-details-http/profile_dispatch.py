"""Collect or verify the Order Details dispatch comparisons."""

from pathlib import Path

from cohesive_evals.order_details.build import Builder
from cohesive_evals.order_details.profiles import DISPATCH, main

if __name__ == "__main__":
    app = Path(__file__).resolve().parent
    main(Builder(app, app.parents[1] / "conditions"), app.parents[3], DISPATCH)
