"""Build a semantic snapshot from the active participant in a separate offline SDK container."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from participant import SDK, stage_packages


def refresh(author, template, published):
    """Publish a complete bundle atomically. A broken candidate build leaves the previous bundle intact."""
    published.mkdir(parents=True, exist_ok=True)
    # Candidate MSBuild targets and the exporter execute in this temporary container.
    # They see only participant files, the verified exporter template and an empty output slot.
    with tempfile.TemporaryDirectory() as directory:
        slot = Path(directory).resolve()
        feed = slot / "offline"
        feed.mkdir()
        stage_packages(template / "Development/packages.lock.json", template / "packages",
                       Path.home() / ".nuget/packages", feed)
        slot = slot / "output"
        slot.mkdir()
        slot.chmod(0o777)
        args = ["docker", "run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--user", "1654:1654", "--pids-limit", "256",
                "--memory", "3g", "--cpus", "2", "--tmpfs", "/tmp:rw,exec,mode=1777,size=1024m",
                "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700", "-e", "DOTNET_CLI_HOME=/tmp/dotnet",
                "-e", "NUGET_PACKAGES=/tmp/cache", "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1",
                "-v", f"{author}:/author:ro", "-v", f"{template}:/template:ro", "-v", f"{slot}:/result",
                "-v", f"{feed}:/offline:ro",
                SDK, "bash", "-euc", """
set -o pipefail
mkdir /tmp/work
cd /tmp/work
tar -C /author --exclude=bin --exclude=obj -cf - src packages global.json Directory.Build.props NuGet.config | tar -xf -
cp -r /template/Development .
cp /template/{dependency-manifest.json,DEVELOPMENT.md} .
# The app owns its lock. The host's exporter references the app, so the
# exporter's transitive closure can change after a valid application edit.
sources=(-s /offline -s /author/packages)
dotnet restore src/Fulfillment.Application --locked-mode "${sources[@]}"
dotnet restore Development --force-evaluate "${sources[@]}"
# Do not accept a different app closure chosen by the exporter restore.
cmp src/Fulfillment.Application/packages.lock.json /author/src/Fulfillment.Application/packages.lock.json
dotnet build Development --no-restore -m:1
# Snapshot the immutable template mounted by server_manifest, not a
# generated lock that exists only in this private build directory.
cp /template/Development/packages.lock.json Development/packages.lock.json
dotnet Development/bin/Debug/net10.0/Fulfillment.Development.dll /tmp/work
cp artifacts/development.json /result/development.json
"""]
        subprocess.run(args, check=True, timeout=180)
        # Read only a bounded ordinary file after all candidate processes have exited.
        fd = os.open(slot / "development.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as result:
            info = os.fstat(result.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16 * 1024 * 1024:
                raise ValueError("Exporter output must be a bounded regular file")
            data = result.read()
        if not isinstance(json.loads(data).get("documents"), list):
            raise ValueError("Exporter returned no document collection")
        with tempfile.NamedTemporaryFile(dir=published, delete=False) as out:
            out.write(data)
        os.chmod(out.name, 0o644)
        os.replace(out.name, published / "development.json")


def server_manifest(author, template, published, manifest):
    """Expose the same declared inputs to the read-only server while keeping exporter tools out of the shell."""
    server = json.loads(manifest.read_text())["mcpServers"]["cohesive"]
    args = list(server["args"])
    mounts = [f"{published}:/work/artifacts:ro"]
    for name in ("src", "packages", "global.json", "Directory.Build.props", "NuGet.config"):
        mounts.append(f"{author / name}:/work/{name}:ro")
    for name in ("Development", "dependency-manifest.json", "DEVELOPMENT.md"):
        mounts.append(f"{template / name}:/work/{name}:ro")
    offset = next(i for i, v in enumerate(args) if v.endswith(":/work:ro"))
    args[offset - 1:offset + 1] = [v for mount in mounts for v in ("-v", mount)]
    return {"mcpServers": {"cohesive": dict(server, args=args)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("author", "template", "published", "base_manifest", "launch_manifest"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    author, template, published = args.author.resolve(), args.template.resolve(), args.published.resolve()
    refresh(author, template, published)
    args.launch_manifest.write_text(json.dumps(server_manifest(author, template, published, args.base_manifest),
                                             indent=2) + "\n")
