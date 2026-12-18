"""Prepare and qualify the #339 author starter on one published application and reader SDK."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.evidence import read_json
from controls import DEFECTS, PROJECT, caught, plant
from mounts import extract_tool
from sdk_release import relock
from stage_sdk import change_sdk
from study import IMAGE, cli_mounts
from trial import BASE, HERE, apply, grade, panel, tool_digest

FOLDER = Path(__file__).resolve().parent
SDK = read_json(FOLDER / "sdk.json")


def refresh(starter, cli):
    """Build with empty caches and refresh from scratch twice. Only publish the clean export."""
    destination = starter / "artifacts/development.json"
    destination.unlink()
    docker = ["docker", "run", "--rm", "--network", "none", "--read-only", "--user", "1654:1654",
              "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "2", "--memory", "3g",
              "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
              *cli_mounts("cohesive", cli, tool_digest(cli)), "-v", f"{starter}:/starter:ro", IMAGE]
    # Keep build outputs and the surgical edit used to check freshness out of the starter.
    script = """
        cp -R /starter /tmp/work
        cd /tmp/work
        dotnet build src/Fulfillment.Application -p:RestoreLockedMode=true >&2
        dotnet run --project tests/Fulfillment.Tests >&2
        dotnet run --project Development -- "$PWD" >&2
        cp artifacts/development.json /tmp/clean.json
        cohesive explain partner
        echo '// refresh probe' >> src/Fulfillment.Application/PartnerRecovery.cs
        dotnet run --project Development -- "$PWD" >&2
        cohesive explain partner
        cat /tmp/clean.json
    """
    raw = subprocess.check_output([*docker, "sh", "-ec", script], timeout=210)
    first, second, export = raw.split(b"\n", 2)
    a, b = json.loads(first), json.loads(second)
    if any(row["freshness"] != "declared inputs match" or not row["facts"] for row in (a, b)):
        raise ValueError("Stale or empty CLI answers after export")
    if a["snapshotId"] == b["snapshotId"]:
        raise ValueError("Source edit did not change export identity")
    destination.write_bytes(export)
    # Verify against the mounted files too, without any object cache or generated files from the build.
    answer = subprocess.check_output([*docker, "sh", "-ec", "cd /starter && cohesive explain partner"], timeout=60)
    if json.loads(answer)["freshness"] != "declared inputs match":
        raise ValueError("Export does not match the participant mount")


def prepare(base, feed, root):
    """Keep all author code and guides unchanged. Replace packages and repair only the exporter."""
    source = base / "inputs/2"
    if tool_digest(source) != BASE["cases"]["2"]["tree"] or tool_digest(base / "cli") != BASE["digest"]:
        raise ValueError("Expected the exact #339 source and launcher")
    work = root / "starter"
    shutil.copytree(source, work)
    change_sdk(work, feed, SDK)
    apply(work, FOLDER / "exporter.patch")
    project = work / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(SDK["previous"], SDK["revision"][:8]))
    relock(work, "Development")
    cli = root / "cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    shutil.copy(base / "cli/cohesive", cli)
    for target in (work, cli):
        shutil.copyfile(feed / "dependency-manifest.json", target / "dependency-manifest.json")
    refresh(work, cli)
    for name in ("reference", *DEFECTS):
        target = root / ("reference" if name == "reference" else f"controls/{name}/app")
        shutil.copytree(work, target)
        apply(target, HERE / "reference.patch")
        if name in DEFECTS:
            plant(target / PROJECT, DEFECTS[name])


def qualify(root, archive, previous, group):
    """Run a disjoint shard of the original schedules or the six single-defect controls."""
    if group == "controls":
        for name, fault in DEFECTS.items():
            folder = root / "controls" / name
            grade(folder / "app", archive, previous, folder / "grades", [fault.case])
            if not caught(read_json(folder / "grades" / (fault.case + ".json")), fault):
                raise ValueError(f"Unqualified fault {name}")
        return
    grade(root / "reference", archive, previous, root / "qualified", list(panel(previous))[int(group)::3])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["stage", "controls", "0", "1", "2"])
    for name in ("root", "base", "feed", "archive", "previous"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.step == "stage":
        prepare(args.base, args.feed, args.root)
    else:
        qualify(args.root, args.archive, args.previous, args.step)
