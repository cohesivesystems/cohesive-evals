"""Rehydrate W1 and W2 applications from sealed remainder sources and the published SDK feed."""

import argparse
import runpy
from pathlib import Path
import shutil
import subprocess
import sys

from native_parent import HERE, prepare, transfer as t
from sdk_release import checked, relock, upgrade as upgrade_sdk

HISTORY = HERE.parent / "audit-history"
sys.path.insert(0, str(HISTORY))
# The transfer driver already loaded a different module named qualify.
history = runpy.run_path(str(HISTORY / "qualify.py"))

W2_MANIFEST = "97242be4363c4edd904e5bea9fbf3cdc65ec6aa442a0c5a79cb8869d93adc123"
MANIFEST = "c2cef4b95d32543254c946eacfbf245e9179b7b9475542f21efecc4409dca775"


def prepare_w1_sdk(parent, feed):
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
        prepare_w1_sdk(parent, args.feed)
    else:
        parent = history["reconstruct"](args.pair, root)
    work = root / "work"
    shutil.copytree(parent, work)
    if args.arm == "conventional":
        shutil.copy(HERE / "ShipmentCustomer.cs", work / t.PROJECT)
    t.apply(work, HERE / (args.arm + ".patch"))
    if args.subscriptions:
        attach_subscriptions(args.arm, work)
        if args.arm == "cohesive":
            # Only advance the SDK after verifying the exact W1 application.
            previous = t.read_json(HERE / "subscription-results.json")["sdkRevision"][:8]
            upgrade_sdk(work, args.subscription_feed, previous, W2_MANIFEST)


def attach_subscriptions(arm, work):
    """Require the exact W1 predecessor before applying a fixed-choice W2 overlay."""
    original = t.read_json(HERE / "subscription-results.json")["references"][arm]
    if t.digest(work) != original["source"]:
        raise ValueError(f"Unexpected {arm} W1 source")
    stage = HERE / "subscriptions"
    if arm != "alchemy":
        shutil.copy(stage / "Subscribers.cs", work / t.PROJECT)
    t.apply(work, stage / (arm + ".patch"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["cohesive", "conventional", "alchemy"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--image")
    parser.add_argument("--subscriptions", action="store_true", help="Evolve the W1 reference through W2")
    parser.add_argument("--subscription-feed", type=Path, help="Published W2 SDK for the Cohesive overlay")
    options = parser.parse_args()
    if (options.subscription_feed is not None) != (options.arm == "cohesive" and options.subscriptions):
        parser.error("--subscription-feed is required only for the Cohesive W2 reference")
    build(options)
