"""Prepare W10 from the exact W9 starter, pinning the typed history SDK for Cohesive."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prepare_webhooks import t, upgrade_sdk

MANIFEST = "49f7abb414c73b5bd192d17c6082c3863a7ff75dd53158eccfab9c5b96c0b7ff"


def prepare(arm, parent, output, feed=None):
    """Reject a different starter and apply the register overlay in a clean copy."""
    prior = t.read_json(HERE.parent / "replay/results.json")
    if t.digest(parent) != prior["references"][arm]["after"]["source"]:
        raise ValueError(f"Unexpected W9 digest for {arm}")
    shutil.copytree(parent, output)
    if arm == "cohesive":
        upgrade_sdk(output, feed, prior["sdkRevision"][:8], MANIFEST)
    if arm != "alchemy":
        t.apply(output, HERE / "operations.patch")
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
