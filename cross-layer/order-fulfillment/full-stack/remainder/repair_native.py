"""Reproduce the unscored native repair from an arm's carried source and the published SDK release."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from participant import SDK

OLD = "b38e6b49"
NEW = "75fecb77"


def checked(path, expected):
    """Reject a substituted SDK asset before copying it into the local-only NuGet feed."""
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"Incorrect release digest for {path.name}")
    return path


def repair(source, feed, output):
    """Copy a fresh checkpoint, apply the repair and resolve its new lock in the pinned Linux SDK."""
    manifest = checked(feed / "dependency-manifest.json", "b25b2c5ac8b6f73a89b3e4512f8456d20375fe4332f21af000af6f5c034ad6a3")
    companion = checked(feed / "development-tools.sha256", "2437830b2d8b5af1df2f1b6ddc7085d2fe4ffc6e3d9fa6f6890b09c6c6649f07")
    hashes = {item["file"]: item["sha256"] for item in json.loads(manifest.read_text())["packages"]}
    for line in companion.read_text().splitlines():
        digest, name = line.split()
        hashes[name] = digest
    shutil.copytree(source, output)
    subprocess.run(["git", "apply", "--no-index", str(HERE / "repairs/cohesive.patch")], cwd=output, check=True)
    for old in (output / "packages").glob(f"*.{OLD}.nupkg"):
        name = old.name.replace(OLD, NEW)
        shutil.copyfile(checked(feed / name, hashes[name]), old.with_name(name))
        old.unlink()
    project = output / "src/Fulfillment.Application/Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace(OLD, NEW))
    # Only the lockfile is writable. Compiler intermediates and package caches stay inside the container.
    lock = project.with_name("packages.lock.json")
    lock.chmod(0o666)
    subprocess.run(["docker","run","--rm","--network","none","--read-only","--user","1654:1654",
        "--cap-drop","ALL","--security-opt","no-new-privileges","--tmpfs","/tmp:rw,exec,mode=1777",
        "--tmpfs","/home/app:uid=1654,gid=1654,mode=700","-e","DOTNET_CLI_HOME=/tmp/dotnet","-e","NUGET_PACKAGES=/tmp/nuget","-v",f"{output}:/input:ro",
        "-v",f"{lock}:/export.lock",SDK,"sh","-ec",
        "cp -R /input /tmp/work && cd /tmp/work && dotnet restore src/Fulfillment.Application --force-evaluate && cp src/Fulfillment.Application/packages.lock.json /export.lock"],check=True)
    lock.chmod(0o644)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "feed", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    repair(args.source.resolve(), args.feed.resolve(), args.output.resolve())
