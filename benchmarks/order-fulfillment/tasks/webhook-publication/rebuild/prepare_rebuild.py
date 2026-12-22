"""Prepare W10 from the exact W9 starter, keeping packages and dependency locks unchanged."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prepare_webhooks import t


def prepare(arm, parent, output):
    """Reject a different starter and apply the register overlay in a clean copy."""
    prior = t.read_json(HERE.parent / "replay/results.json")
    if t.digest(parent) != prior["references"][arm]["after"]["source"]:
        raise ValueError(f"Unexpected W9 digest for {arm}")
    shutil.copytree(parent, output)
    if arm != "alchemy":
        t.apply(output, HERE / "operations.patch")
    t.apply(output, HERE / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.arm, args.parent.resolve(), args.output.resolve())
