"""Upgrade the host-only semantic exporter and select the released MCP server for a trial."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
for sibling in ("driver","remainder","mcp"):
    sys.path.insert(0,str(HERE.parent/sibling))
from mounts import configure
from participant import SDK, stage_packages
from sdk_release import checked


def prepare(source, previous, feed, output, *, server_feed=None,
            manifest_hash="b25b2c5ac8b6f73a89b3e4512f8456d20375fe4332f21af000af6f5c034ad6a3",
            tools_hash="2437830b2d8b5af1df2f1b6ddc7085d2fe4ffc6e3d9fa6f6890b09c6c6649f07"):
    """Restore the exporter offline from verified published assets and write a host-only server manifest."""
    manifest = checked(feed/"dependency-manifest.json",manifest_hash)
    companions = checked(feed/"development-tools.sha256",tools_hash)
    version = json.loads(manifest.read_text())["packageVersion"]
    template = output/"cohesive-mcp"
    shutil.copytree(source,template)
    shutil.copytree(previous/"Development", template/"Development",ignore=shutil.ignore_patterns("bin","obj"))
    shutil.copyfile(previous/"DEVELOPMENT.md",template/"DEVELOPMENT.md")
    shutil.copyfile(manifest,template/manifest.name)
    for line in companions.read_text().splitlines():
        digest,name=line.split()
        shutil.copyfile(checked(feed/name,digest),template/"packages"/name)
    # Reuse the external dependencies admitted for the prior exporter without exposing its older SDK.
    inherited = output / "previous-exporter-feed"
    inherited.mkdir()
    stage_packages(previous/"Development/packages.lock.json",previous/"packages",Path.home()/".nuget/packages",inherited)
    for package in inherited.glob("*.nupkg"):
        if not package.name.startswith("Cohesive."):
            shutil.copyfile(package,template/"packages"/package.name)
    project = next((template/"Development").glob("*.csproj"))
    old = json.loads((previous/"dependency-manifest.json").read_text())["packageVersion"]
    project.write_text(project.read_text().replace(old,version))
    lock = project.with_name("packages.lock.json")
    lock.chmod(0o666)
    subprocess.run(["docker","run","--rm","--network","none","--read-only","--user","1654:1654",
        "--cap-drop","ALL","--security-opt","no-new-privileges","--tmpfs","/tmp:rw,exec,mode=1777",
        "--tmpfs","/home/app:uid=1654,gid=1654,mode=700","-e","DOTNET_CLI_HOME=/tmp/dotnet",
        "-v",f"{template}:/input:ro","-v",f"{lock}:/export.lock",SDK,"sh","-ec",
        "cp -R /input /tmp/work && cd /tmp/work && dotnet restore Development --force-evaluate && cp Development/packages.lock.json /export.lock"],check=True)
    lock.chmod(0o644)
    configure(output, server_feed or feed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","previous","feed","output"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    prepare(*(p.resolve() for p in vars(args).values()))
