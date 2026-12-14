"""Prepare a registered Order Details comparison outside this checkout."""

import argparse
from pathlib import Path

from cohesive_evals.order_details.build import Builder
from cohesive_evals.order_details.experiments import REGISTRY

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--sdk", type=Path)
    experiments = parser.add_mutually_exclusive_group()
    for name in REGISTRY:
        if REGISTRY[name].selectable:
            experiments.add_argument(
                "--" + name, dest="experiment", action="store_const", const=name
            )
    args = parser.parse_args()
    app = Path(__file__).resolve().parent
    work = args.work.resolve()
    if work.is_relative_to(app.parents[3]):
        parser.error("Select a working directory outside the evaluation checkout")
    Builder(app, app.parents[1] / "conditions").prepare(
        work, args.sdk.resolve() if args.sdk else None, args.experiment
    )
