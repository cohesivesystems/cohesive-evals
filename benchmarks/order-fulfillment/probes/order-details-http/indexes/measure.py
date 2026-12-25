"""Compare matching order indexes on the same live HTTP hosts using disposable PGlite databases."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.indexed import report, run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", type=Path, help="Recompute and compare a retained summary"
    )
    args = parser.parse_args()
    if args.verify:
        if report(args.verify) != read_json(args.verify / "summary.json"):
            raise ValueError("Summary changed")
    else:
        root = Path.cwd()
        evidence = root / "results"
        evidence.mkdir()
        reference = {}
        for prepared in (True, False):
            name = "prepared" if prepared else "default"
            dump(evidence / f"{name}.json", run(root, prepared, reference))
        dump(evidence / "summary.json", report(evidence))
