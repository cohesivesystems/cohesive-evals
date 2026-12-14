"""Upgrade an eval participant from a verified development SDK and restore its application lock offline."""
import hashlib
import json
import shutil
import subprocess
from participant import SDK


def checked(path, expected):
    """Reject a substituted SDK asset before copying it into the local-only NuGet feed."""
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"Incorrect release digest for {path.name}")
    return path


def upgrade(output, feed, previous, manifest_hash, tools_hash=None):
    """Replace installed SDK packages in a disposable participant copy and resolve its new lockfile."""
    manifest = checked(feed / "dependency-manifest.json", manifest_hash)
    hashes = {item["file"]: item["sha256"] for item in json.loads(manifest.read_text())["packages"]}
    if tools_hash is not None:
        companion = checked(feed / "development-tools.sha256", tools_hash)
        for line in companion.read_text().splitlines():
            digest, name = line.split()
            hashes[name] = digest
    revision = json.loads(manifest.read_text())["sourceRevision"][:8]
    for old in (output / "packages").glob(f"*.{previous}.nupkg"):
        name = old.name.replace(previous, revision)
        shutil.copyfile(checked(feed / name, hashes[name]), old.with_name(name))
        old.unlink()
    project = output / "src/Fulfillment.Application/Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace(previous, revision))
    # Only the lockfile is writable. Compiler intermediates and package caches stay inside the container.
    lock = project.with_name("packages.lock.json")
    lock.chmod(0o666)
    subprocess.run(["docker","run","--rm","--network","none","--read-only","--user","1654:1654",
        "--cap-drop","ALL","--security-opt","no-new-privileges","--tmpfs","/tmp:rw,exec,mode=1777",
        "--tmpfs","/home/app:uid=1654,gid=1654,mode=700","-e","DOTNET_CLI_HOME=/tmp/dotnet","-e","NUGET_PACKAGES=/tmp/nuget","-v",f"{output}:/input:ro",
        "-v",f"{lock}:/export.lock",SDK,"sh","-ec",
        "cp -R /input /tmp/work && cd /tmp/work && dotnet restore src/Fulfillment.Application --force-evaluate && cp src/Fulfillment.Application/packages.lock.json /export.lock"],check=True)
    lock.chmod(0o644)
