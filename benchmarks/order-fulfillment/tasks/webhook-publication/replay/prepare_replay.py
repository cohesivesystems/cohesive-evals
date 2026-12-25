"""Apply W9 historical enrollment to an exact W8 application with the pinned subscription SDK."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prepare_webhooks import t, upgrade_sdk

MANIFEST = "09ebb6781473f7ca7dbacddf7a6fd81b860946bdc50972c5e44983f089c25617"


def prepare(arm, parent, output, feed=None):
    """Verify the W8 source digest before copying and applying the replay delta."""
    prior = t.read_json(HERE.parent / "filters/results.json")
    if t.digest(parent) != prior["references"][arm]["after"]["source"]:
        raise ValueError(f"Unexpected W8 digest for {arm}")
    shutil.copytree(parent, output)
    if arm == "cohesive":
        upgrade_sdk(output, feed, prior["sdkRevision"][:8], MANIFEST)
    elif arm == "conventional":
        shutil.copy(HERE / "Enrollment.cs", output / t.PROJECT)
    t.apply(output, HERE / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--feed", type=Path)
    args = parser.parse_args()
    if (args.feed is not None) != (args.arm == "cohesive"):
        parser.error("Only the Cohesive application needs --feed")
    prepare(args.arm, args.parent.resolve(), args.output.resolve(), args.feed)
