"""Reconstruct a post-session recovery reference from the frozen source and the pinned SDK release."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PROJECT = Path("src/Fulfillment.Application")


def upgrade(output, feed):
    """Verify every replacement package before restoring the native reference against the new release."""
    manifest = json.loads((HERE / "sdk.json").read_text())
    version = manifest["packageVersion"]
    for record in manifest["packages"]:
        package = feed / record["file"]
        with package.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != record["sha256"]:
                raise ValueError(f"SDK digest mismatch for {package.name}")
        shutil.copyfile(package, output / "packages" / package.name)
    project = output / PROJECT / "Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace("0.1.0-eval.038c8b55", version))


def prepare(source, output, arm, feed):
    """Copy the admitted files, apply the reviewed changes and resolve one offline lockfile."""
    native = arm != "conventional"
    if native and feed is None:
        raise ValueError("Native references require the published SDK package directory.")
    shutil.copytree(source, output)
    host = output / PROJECT
    for name in ("ShipmentContracts.cs", "AcceptedShipment.cs" if native else "ShipmentQueue.cs"):
        shutil.copyfile(HERE / name, host / name)
    patch = HERE / ("cohesive.patch" if native else "conventional.patch")
    subprocess.run(["git", "apply", str(patch)], cwd=output, check=True)
    if native:
        upgrade(output, feed)
    with TemporaryDirectory() as cache:
        subprocess.run(["dotnet", "restore", str(host), "--force-evaluate", "--packages", cache],
                       cwd=output, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("--sdk-feed", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.arm, args.sdk_feed)
