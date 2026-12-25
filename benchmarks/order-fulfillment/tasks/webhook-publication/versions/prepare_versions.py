"""Apply W7 wire projections to an exact W6 application without replacing any packages."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from verify import t


def prepare(arm, parent, output):
    """Verify the W6 source digest before copying and applying the version-specific delta."""
    prior = t.read_json(HERE.parent / "redelivery/results.json")
    if t.digest(parent) != prior["references"][arm]["after"]["source"]:
        raise ValueError(f"Unexpected W6 digest for {arm}")
    shutil.copytree(parent, output)
    if arm != "alchemy":
        shutil.copy(HERE / "WebhookPayloads.cs", output / t.PROJECT)
    t.apply(output, HERE / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.arm, args.parent.resolve(), args.output.resolve())
