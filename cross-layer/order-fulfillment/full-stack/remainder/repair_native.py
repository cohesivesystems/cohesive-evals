"""Reproduce the unscored native repair from an arm's carried source and the published SDK release."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))

from sdk_release import upgrade

OLD = "b38e6b49"


def repair(source, feed, output):
    """Copy a fresh checkpoint, apply the repair and resolve its new lock in the pinned Linux SDK."""
    shutil.copytree(source, output)
    subprocess.run(["git", "apply", "--no-index", str(HERE / "repairs/cohesive.patch")], cwd=output, check=True)
    upgrade(output, feed, OLD, "b25b2c5ac8b6f73a89b3e4512f8456d20375fe4332f21af000af6f5c034ad6a3",
            "2437830b2d8b5af1df2f1b6ddc7085d2fe4ffc6e3d9fa6f6890b09c6c6649f07")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "feed", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    repair(args.source.resolve(), args.feed.resolve(), args.output.resolve())
