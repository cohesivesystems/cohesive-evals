"""Layer W3 on a verified W2 tree and preserve the original archive for recovery checks."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from prepare_webhooks import t, upgrade_sdk

MANIFEST = "be02fd532b7e19213952c2a2d0fbf2d38fdb2eabe81e41cae461604deb95b198"


def prepare(arm, parent, work, feed):
    """Copy a matching W2 source tree and apply only the signing changes and pinned SDK."""
    prior = t.read_json(HERE.parent / "subscriptions/results.json")
    if t.digest(parent / "work") != prior["references"][arm]["subscriptions"]["source"]:
        raise ValueError("W2 application digest mismatch")
    shutil.copytree(parent / "work", work)
    if arm == "cohesive":
        upgrade_sdk(work, feed, prior["sdkRevision"][:8], MANIFEST)
    if arm != "alchemy":
        shutil.copy(HERE / "Credentials.cs", work / t.PROJECT)
    t.apply(work, HERE / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--feed", type=Path)
    args = parser.parse_args()
    if (args.feed is not None) != (args.arm == "cohesive"):
        parser.error("Supply --feed for the Cohesive reference only")
    prepare(args.arm, args.parent.resolve(), args.work.resolve(), args.feed)
