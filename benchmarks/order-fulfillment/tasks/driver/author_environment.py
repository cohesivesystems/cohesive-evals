"""Add a cold-tested offline verification project and shell to qualified author workspaces."""

import argparse
import json
from pathlib import Path
import re
import shutil

from author_database import POSTGRES_ENV, carried_database
from calibration_checkpoints import ARMS, STAGES
from cohesive_evals.evidence import dump, sha
from grade_release import compiled_host, command
from isolation import inspect_inputs
from participant import files

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "environment"
TESTS = Path("tests/Fulfillment.Tests")


def add_tests(work):
    """Install identical project sources and generate a lock using only the original offline SDK."""
    folder = work / TESTS
    folder.mkdir(parents=True)
    for name in ("Fulfillment.Tests.csproj", "Program.cs", "README.md"):
        shutil.copyfile(TEMPLATE / name, folder / name)
    with compiled_host(work) as (host, build):
        build.check_returncode()
        command(host, "dotnet", "restore", str(TESTS), "--configfile", "NuGet.config")
        lock = command(host, "cat", str(TESTS / "packages.lock.json")).stdout
        json.loads(lock)
        (folder / "packages.lock.json").write_text(lock)


def smoke(work, image, archive, digest):
    """Require a fresh locked build, usable tools and database, and a failing untouched suite."""
    with compiled_host(work, image=image, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        command(host, "dotnet", "restore", str(TESTS), "--locked-mode")
        command(host, "dotnet", "build", str(TESTS), "--no-restore")
        result = command(host, "dotnet", "run", "--project", str(TESTS), "--no-build", check=False)
        if result.returncode != 2 or "No verification checks" not in result.stderr:
            raise RuntimeError("The unimplemented verification project must fail explicitly")
        command(host, "sh", "-ec", """
rg -q FrameworkReference tests/Fulfillment.Tests/Fulfillment.Tests.csproj
python3 -c 'import json, zipfile'
python -c 'import sys; assert sys.version_info.major == 3'
unzip -tq "$(find packages -name 'Npgsql.*.nupkg' | head -1)"
jq -e '.version == 1' tests/Fulfillment.Tests/packages.lock.json
""")
        with carried_database(host, archive, digest):
            actual = command(host, "psql", "-XAtw", "-c", "select current_database()").stdout.strip()
            if actual != "orders":
                raise RuntimeError("Wrong participant database")
    return dict(lockedBuild=True, placeholderExit=result.returncode, database=actual)


def prepare(source, destination, image):
    """Bind a new stage to the pinned calibration inputs without mutating the original trees."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Supply an immutable local image ID")
    pins = json.loads((HERE / "evidence/budget-02/inputs.json").read_bytes())
    destination.mkdir(parents=True, exist_ok=False)
    results = {}
    for stage in STAGES:
        before, after = source / stage, destination / stage
        plan = pins["stages"][stage]
        after.mkdir()
        if sha(before / "task.md") != plan["packetSha256"]:
            raise ValueError(f"Task drift at {stage}")
        shutil.copyfile(before / "task.md", after / "task.md")
        results[stage] = {}
        for arm in ARMS:
            pin = plan["arms"][arm]
            work = after / arm / "work"
            seed = after / "evidence" / arm
            seed.mkdir(parents=True)
            archive = seed / "database.dump"
            shutil.copyfile(before / "evidence" / arm / "database.dump", archive)
            shutil.copytree(before / arm / "work", work, symlinks=True)
            if (any(p.is_symlink() for p in work.rglob("*")) or files(work) != pin["source"]
                    or sha(archive) != pin["databaseSha256"]):
                raise ValueError(f"Checkpoint drift at {stage}/{arm}")
            add_tests(work)
            manifest = files(work)
            isolation = inspect_inputs(work.parent, "work", manifest, image=image)
            checks = smoke(work, image, archive, pin["databaseSha256"])
            dump(seed / "checkpoint.json", dict(arm=arm, source=manifest, authorImage=image,
                                               databaseSha256=pin["databaseSha256"], isolation=isolation))
            results[stage][arm] = dict(checks=checks, tests=files(work / TESTS),
                                       checkpoint=sha(seed / "checkpoint.json"))
            print(stage, arm, "ready", flush=True)
        if results[stage]["cohesive"]["tests"] != results[stage]["cohesive-mcp"]["tests"]:
            raise ValueError("Different native verification projects")
    dump(destination / "environment.json", dict(image=image, sdk=pins["sdk"], stages=results,
                                               packages=sha(TEMPLATE / "ubuntu-arm64.sha256")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("image")
    args = parser.parse_args()
    prepare(args.source.resolve(), args.destination.resolve(), args.image)
