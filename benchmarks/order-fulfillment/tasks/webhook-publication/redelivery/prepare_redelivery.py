"""Recreate one W6 application from the exact W5 parent and the pinned local SDK feed."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prepare_webhooks import t, upgrade_sdk

MANIFEST = "15560342133934ecc5d5f92adbec3138308f868a50a7fcbc71b92f9b8da21523"


def prepare(arm, parent, output, feed):
    """Reject a substituted application or package before installing the W6 overlay."""
    prior = t.read_json(HERE.parent / "ordering/results.json")
    if t.digest(parent) != prior["references"][arm]["after"]["source"]:
        raise ValueError(f"Unexpected W5 digest for {arm}")
    shutil.copytree(parent, output)
    if arm == "cohesive":
        upgrade_sdk(output, feed, prior["sdkRevision"][:8], MANIFEST)
    if arm != "alchemy":
        shutil.copy(HERE / "WebhookOperations.cs", output / t.PROJECT)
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
