"""Compare prepared Order Details readers or partition collations with conventional C#."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.prepared import collect, report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--engine", choices=("native", "pglite"), default=None)
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve(), args.engine or "pglite")
    result = report(args.out)
    if args.engine and args.engine != result.get("engine", "pglite"):
        raise ValueError("Wrong engine for this evidence")
    path = args.out / "summary.json"
    if args.verify:
        if result != read_json(path):
            raise ValueError("Stale prepared comparison")
        print("Verified three prepared trials")
    else:
        dump(path, result)
