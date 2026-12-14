"""Collect or verify the Order Details dispatch comparisons."""

from pathlib import Path

from cohesive_evals.order_details.profiles import DISPATCH, main

if __name__ == "__main__":
    app = Path(__file__).resolve().parent
    main(app, app.parents[3], DISPATCH)
