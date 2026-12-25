"""Verify grouped, keyed or compact projection trials against their matched controls."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.factor import collect, report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve(), args.engine)
    summary = report(args.out)
    path = args.out / "summary.json"
    if args.verify:
        if read_json(path) != summary:
            raise ValueError("Summary mismatch")
        print("Verified", path)
    else:
        dump(path, summary)
