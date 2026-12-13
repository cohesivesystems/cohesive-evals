"""Measure server CPU and wall time separately from managed stack sampling."""

import argparse
from pathlib import Path

from cohesive_evals.order_details.sampling import measure, profile

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    args = parser.parse_args()
    root = Path.cwd()
    args.output.mkdir()
    reference = {}
    for prepared in (True, False):
        measure(root, args.output.resolve(), args.engine, prepared, reference)
    profile(root, args.output.resolve(), args.engine, reference)
