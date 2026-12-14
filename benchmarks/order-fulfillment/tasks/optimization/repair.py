"""Reproduce each reference from its cold source and the frozen conventional author's solver."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from sdk_release import upgrade


def repair(work, arm, output, feed):
    """Restore the submitted solver, bind it to the inherited page and use the released native reader."""
    shutil.copytree(work, output, ignore=shutil.ignore_patterns("bin", "obj"))
    subprocess.run(["git", "apply", "--no-index", "--include=src/Fulfillment.Application/PickingPlanStore.cs",
                    str(HERE / "evidence/conventional/session/submission.patch")], cwd=output, check=True)
    profile = "conventional" if arm == "conventional" else "cohesive"
    subprocess.run(["git", "apply", "--no-index", str(HERE / "repairs" / (profile + ".patch"))],
                   cwd=output, check=True)
    if profile == "cohesive":
        upgrade(output, feed, "ad0e9d25",
                "24421522c7494a8bc0d2424f08b306266d50ca2bf98b79ca489d15e30571245e",
                "d88338cee65e312a7d632cf6c0b2519ad2dd1edddee96f002c5291b03a742803")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("output", type=Path)
    parser.add_argument("feed", type=Path)
    args = parser.parse_args()
    repair(args.work.resolve(), args.arm, args.output.resolve(), args.feed.resolve())
