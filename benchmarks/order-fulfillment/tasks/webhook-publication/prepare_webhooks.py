"""Rehydrate W1 applications from sealed remainder sources and the published SDK feed."""

import argparse
import runpy
from pathlib import Path
import shutil
import subprocess
import sys

from native_parent import HERE, prepare, transfer as t
from sdk_release import checked, relock

HISTORY = HERE.parent / "audit-history"
sys.path.insert(0, str(HISTORY))
# The transfer driver already loaded a different module named qualify.
history = runpy.run_path(str(HISTORY / "qualify.py"))

MANIFEST = "2c0322c06f2563a9c3035f89a1d88608abd3ba65afaa8b9dea5b700d7aa7507c"


def upgrade(parent, feed):
    """Remove A1's private field, replace only SDK packages and refresh the offline lock."""
    subprocess.run(["git", "apply", "--no-index", "--reverse", HISTORY / "cohesive/private-field.patch"],
                   cwd=parent, check=True)
    release = t.read_json(checked(feed / "dependency-manifest.json", MANIFEST))
    packages = parent / "packages"
    for old in packages.glob("Cohesive.*.nupkg"):
        old.unlink()
    for item in release["packages"]:
        shutil.copy(checked(feed / item["file"], item["sha256"]), packages)
    project = parent / t.PROJECT / "Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace("147e7120", release["sourceRevision"][:8]))
    relock(parent, str(t.PROJECT))


def build(args):
    """Reconstruct one isolated parent and overlay its W1 reference."""
    root = args.output.resolve()
    if args.arm == "alchemy":
        prepare(root, args.image)
        parent = root / "parent"
        (root / "work").rename(parent)
    elif args.arm == "cohesive":
        parent = history["sdk_parent"](args.pair, root, args.previous)
        upgrade(parent, args.feed)
    else:
        parent = history["reconstruct"](args.pair, root)
    work = root / "work"
    shutil.copytree(parent, work)
    if args.arm != "alchemy":
        shutil.copy(HERE / "ShipmentCustomer.cs", work / t.PROJECT)
    t.apply(work, HERE / (args.arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["cohesive", "conventional", "alchemy"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--image")
    build(parser.parse_args())
