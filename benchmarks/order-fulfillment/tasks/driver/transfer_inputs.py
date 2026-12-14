"""Prepare fresh application inputs for a new transfer cohort without touching the SDK worktree."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from author_database import POSTGRES_ENV, carried_database, seed_for
from author_environment import add_tests
from author_typescript import prepare as prepare_node
from participant import PROJECT, cold_build, stage
from preview_release import baseline
from sdk_release import relock
from transfer import ARMS, DOTNET, HERE, NODE, PLAN, REPO, compiled_host, digest, http, read_json, record, serve, sha, verify
from prepare import VERSION, source

# Only adapters and supporting libraries missing from the discovery feed need to be packed.
ADDITIONAL = """
adapters/Cohesive.Adapters.Sql Cohesive.Processes.Distribution adapters/Cohesive.Adapters.Postgres
Cohesive.Infra Cohesive.Relations.Infra adapters/Cohesive.Adapters.Postgres.Infra
adapters/Cohesive.Adapters.Postgres.Services Cohesive.Cli Cohesive.Host Cohesive.Application
adapters/Cohesive.Adapters.AspNet Cohesive.Analyzers Cohesive.Simulation
""".split()


def pack(root, sdk, inputs):
    """Extend the exact guides packages from an exported copy of the same pinned revisions."""
    feed = root / "feed"
    feed.mkdir()
    for package in (inputs / "guides/packages").glob("Cohesive.*.nupkg"):
        shutil.copyfile(package, feed / package.name)
    source(sdk, root / "sdk")
    for project in ADDITIONAL:
        subprocess.run(["dotnet", "pack", project, "-o", feed, "-c", "Release", "-v:q",
                        "-p:NuGetAudit=false", f"-p:Version={VERSION}", f"-p:PackageVersion={VERSION}"],
                       cwd=root / "sdk/src", check=True)


def applications(root):
    """Materialize the step-zero applications using the existing pinned fixture builder."""
    # The historical builder imports its own prepare module and must run separately.
    subprocess.run([sys.executable, HERE.parent / "build.py", root / "pair"],
                   env=dict(os.environ, PYTHONPATH=str(REPO)), check=True)
    for patch in (HERE.parents[1] / "lifecycle-sequences/reference/conventional.patch",
                  HERE.parent / "checkpoint/conventional.patch"):
        subprocess.run(["git", "apply", patch], cwd=root / "pair/conventional", check=True)
    for arm in ("conventional", "cohesive"):
        host = root / "pair" / arm
        work = root / "dotnet" / arm
        cache = Path.home() / ".nuget/packages"
        stage(host, work, cache=cache, cohesive=False)
        if arm == "cohesive":
            from cohesive_evals.harness.sandbox import stage_packages

            old = read_json(host / "dependency-manifest.json")["packageVersion"]
            project = work / PROJECT / "Fulfillment.Application.csproj"
            project.write_text(project.read_text().replace(old, VERSION))
            for package in (work / "packages").glob(f"Cohesive.*.{old}.nupkg"):
                package.unlink()
            for package in (root / "feed").glob("*.nupkg"):
                shutil.copyfile(package, work / "packages" / package.name)
            subprocess.run(["dotnet", "restore", PROJECT, "--force-evaluate", "--configfile", "NuGet.config"],
                           cwd=work, check=True)
            stage_packages(work / PROJECT / "packages.lock.json", root / "feed", cache, work / "packages")
            shutil.rmtree(work / PROJECT / "obj")
            # The host cache may have an older pack at the same version. Only the
            # cold, offline container can lock the bytes in this specific feed.
            relock(work, str(PROJECT))
        cold_build(work)
        add_tests(work)


def qualify(root, plan):
    """Verify locked applications against their inherited PostgreSQL archives before model use."""
    sources = {}
    for arm in ("conventional", "cohesive", *ARMS):
        node = arm in ARMS
        image = plan["images"][arm if node else "dotnet"]
        if node:
            inputs, image = prepare_node(arm, root / ("initial-" + arm), image=image)
            work = inputs / arm
        else:
            work = root / "dotnet" / arm
        with compiled_host(work, image=image, runtime=NODE if node else DOTNET, environment=POSTGRES_ENV) as (host, build):
            build.check_returncode()
            with carried_database(host, *seed_for("conventional" if node else arm)):
                if node:
                    if baseline(host)["kind"] != "passed":
                        raise ValueError(f"Startup mismatch for {arm}")
                else:
                    with serve(host):
                        if http(host) != (200, dict(id="legacy", status="Packed", held=True, remaining=3)):
                            raise ValueError(f"Startup mismatch for {arm}")
        sources[arm] = digest(work)
    return sources


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "sdk", "inputs"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    inputs = args.inputs.resolve()
    verify(inputs)
    root.mkdir(parents=True, exist_ok=False)
    pack(root, args.sdk.resolve(), inputs)
    applications(root)
    plan = read_json(PLAN)
    plan.update(sdk=sha(inputs / "inputs.json"), sources=qualify(root, plan))
    record(root / "candidate-plan.json", plan)
