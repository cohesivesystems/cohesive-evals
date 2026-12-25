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
    parser.add_argument(
        "--reverse-start",
        action="store_true",
        help="Start hosts in reverse order with the same timed schedule",
    )
    args = parser.parse_args()
    if not args.verify:
        collect(
            Path.cwd(),
            args.out.resolve(),
            args.engine or "pglite",
            reverse_start=args.reverse_start,
        )
    if args.reverse_start:
        from cohesive_evals.order_details.prepared import comparison
        from cohesive_evals.paired import TRIALS

        expected = list(reversed(comparison(args.out).labels))
        for trial in TRIALS:
            if read_json(args.out / trial / "prepared.json").get("startup") != expected:
                raise ValueError("Wrong service startup order")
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
