"""Rebuild one W4 or W5 reference from its verified predecessor without touching its database."""

import argparse
from pathlib import Path
import shutil

from qualify_isolation import HERE, t


def prepare(arm, previous, output, *, stage="W4"):
    """Verify the parent digest and apply the stage's audited application delta."""
    parent, grade, overlay = {
        "W4": (HERE.parent / "signing", "signing", HERE),
        "W5": (HERE, "after", HERE.parent / "ordering"),
    }[stage]
    references = t.read_json(parent / "results.json")["references"]
    if t.digest(previous) != references[arm][grade]["source"]:
        raise ValueError(f"{arm} parent digest mismatch for {stage}")
    shutil.copytree(previous, output)
    if arm != "cohesive":
        t.apply(output, overlay / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", choices=["W4", "W5"], default="W4")
    args = parser.parse_args()
    prepare(args.arm, args.previous.resolve(), args.output.resolve(), stage=args.stage)
