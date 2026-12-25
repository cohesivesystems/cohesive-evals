"""Upgrade an eval participant from a verified development SDK and restore its application lock offline."""
import hashlib
import json
import shutil
import stat
import subprocess
from participant import SDK


def checked(path, expected):
    """Reject a substituted SDK asset before copying it into the local-only NuGet feed."""
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"Incorrect release digest for {path.name}")
    return path


def upgrade(output, feed, previous, manifest_hash, tools_hash=None, *, include_tests=False):
    """Verify SDK packages and relock the app and optionally its submitted tests in a disposable copy."""
    manifest = json.loads(checked(feed / "dependency-manifest.json", manifest_hash).read_text())
    hashes = {item["file"]: item["sha256"] for item in manifest["packages"]}
    if tools_hash is not None:
        companion = checked(feed / "development-tools.sha256", tools_hash)
        for line in companion.read_text().splitlines():
            digest, name = line.split()
            hashes[name] = digest
    revision = manifest["sourceRevision"][:8]
    for old in (output / "packages").glob(f"*.{previous}.nupkg"):
        name = old.name.replace(previous, revision)
        shutil.copyfile(checked(feed / name, hashes[name]), old.with_name(name))
        old.unlink()
    projects = ["src/Fulfillment.Application"]
    if include_tests:
        projects.append("tests/Fulfillment.Tests")
    for directory in projects:
        folder = output / directory
        project = folder / f"{folder.name}.csproj"
        project.write_text(project.read_text().replace(previous, revision))
        relock(output, directory)


def relock(output, directory):
    """Refresh one project lock offline. Restore permissions even if Docker or NuGet fails."""
    lock = output / directory / "packages.lock.json"
    mode = stat.S_IMODE(lock.stat().st_mode)
    # Only the exported lock is writable. Compiler outputs and caches stay inside the container.
    lock.chmod(0o666)
    try:
        subprocess.run([
            "docker", "run", "--rm", "--network", "none", "--read-only", "--user", "1654:1654",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,exec,mode=1777",
            "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700", "-e", "DOTNET_CLI_HOME=/tmp/dotnet",
            "-e", "NUGET_PACKAGES=/tmp/nuget", "-v", f"{output}:/input:ro", "-v", f"{lock}:/export.lock",
            SDK, "sh", "-ec", 'cp -R /input /tmp/work && cd /tmp/work && dotnet restore "$1" --force-evaluate '
            '&& cp "$1/packages.lock.json" /export.lock', "sh", directory,
        ], check=True)
    finally:
        lock.chmod(mode)
