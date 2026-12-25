"""Reconstruct each pinned starter from its settlement input and the published membership SDK."""
import argparse
from pathlib import Path
import shutil

from author_session import tool_digest
from cohesive_evals.evidence import read_json
from mounts import configure, extract_tool
from participant import files, stage_packages
from sdk_release import checked
from stage import HERE, PARENTS
from warehouse_replay import apply

MANIFEST = "c34ea1a3136a2cad106fbf485abf93258bb44c41c4c945fd94e0f7a8c3bdd8ea"


def build(root, parents, feed, cache):
    """Reject a different historical input, application closure or discovery tool before dispatch."""
    manifest = checked(feed / "dependency-manifest.json", MANIFEST)
    packages = {p["file"]: p["sha256"] for p in read_json(manifest)["packages"]}
    specs = read_json(HERE / "pins/sources.json")
    for arm, spec in specs.items():
        ancestor = "conventional" if arm == "conventional" else "cohesive-mcp"
        work = parents / ancestor
        if files(work) != read_json(PARENTS / ancestor / "input/checkpoint.json")["source"]:
            raise ValueError(f"Wrong settlement parent for {arm}")
        target = root / "inputs" / arm / "work"
        shutil.copytree(work, target, ignore=shutil.ignore_patterns("Cohesive.*.nupkg"))
        apply(target, HERE / "starters" / f"{arm}.patch")
        for name in spec["sdk"]:
            shutil.copyfile(checked(feed / name, packages[name]), target / "packages" / name)
        if tool_digest(target) != spec["tree"]:
            raise ValueError(f"Unexpected starter contents for {arm}")

    native = root / "inputs/cohesive/work"
    shutil.copytree(native, root / "inputs/cohesive-mcp/work")
    template = root / "template"
    shutil.copytree(native, template)
    shutil.copytree(HERE / "Development", template / "Development")
    shutil.copy(HERE / "DEVELOPMENT.md", template)
    shutil.copy(manifest, template)
    stage_packages(template / "Development/packages.lock.json", feed, cache, template / "packages")
    configure(root, feed)
    cli = root / "host-only/cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    shutil.copy(manifest, cli)
    launcher = cli / "cohesive"
    launcher.write_text('#!/bin/sh\nexec dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll "$@"\n')
    launcher.chmod(0o755)
    pins = read_json(HERE / "pins/cohesive-mcp.json")
    for path, field in [(cli, "discoveryCliSha256"), (cli.parent / "server", "serverTreeSha256")]:
        if tool_digest(path) != pins[field]:
            raise ValueError(f"Incorrect {path.name} tool tree")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("parents", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".nuget/packages")
    args = parser.parse_args()
    build(args.root.resolve(), args.parents, args.feed, args.cache)
