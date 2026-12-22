"""Rebuild one W4 reference from its qualified W3 application without touching its database."""

import argparse
from pathlib import Path
import shutil

from qualify_isolation import HERE, t


def prepare(arm, previous, output):
    """Require a sealed W3 tree and apply only the recipient progress changes."""
    references = t.read_json(HERE.parent / "signing/results.json")["references"]
    if t.digest(previous) != references[arm]["signing"]["source"]:
        raise ValueError(f"{arm} W3 application digest mismatch")
    shutil.copytree(previous, output)
    if arm != "cohesive":
        t.apply(output, HERE / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.arm, args.previous.resolve(), args.output.resolve())
