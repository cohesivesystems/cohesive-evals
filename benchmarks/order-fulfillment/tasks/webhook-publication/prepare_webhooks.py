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

MANIFEST = "5fde7e915aad648e730bde3b01a3c82ffdb7ac310417fa92cf33e2727be3b6b9"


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
    version = release["packageVersion"]
    source = project.read_text().replace("0.1.0-eval.147e7120", version)
    dependency = f'<PackageReference Include="Cohesive.Adapters.Postgres.Integrations" Version="[{version}]" />'
    marker = '<PackageReference Include="Cohesive.Adapters.Postgres.Services"'
    if source.count(marker) != 1:
        raise ValueError("Unexpected W1 starter project")
    project.write_text(source.replace(marker, dependency + "\n" + marker))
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
    if args.arm == "conventional":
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
