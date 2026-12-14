"""Compare two trusted Cohesive revisions and conventional C# on the frozen twelve-input task."""
import argparse
from itertools import permutations
from pathlib import Path
import platform
import shutil
import subprocess
import xml.etree.ElementTree as ET

from benchmark import BASE, HERE, build, pilot, sample
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def compile_sdk(folder, template, adapter):
    """Reuse the staged reference and substitute a source project for the pinned SDK packages."""
    shutil.copytree(template, folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log", "packages.lock.json"))
    project = folder / "LoadSearch.csproj"
    tree = ET.parse(project)
    group = tree.find("ItemGroup")
    for package in group.findall("PackageReference"):
        if package.get("Include").startswith("Cohesive."):
            group.remove(package)
    ET.SubElement(group, "ProjectReference", Include=str(adapter))
    tree.write(project)
    with (folder / "build.log").open("w") as log:
        run("dotnet", "build", "-c", "Release", "-p:Variant=Cohesive", "-p:NuGetAudit=false",
            cwd=folder, stdout=log, stderr=subprocess.STDOUT)


def compare(output, sdk, revision, baseline=None, *, diagnose=False):
    """Gate all timings on matching the qualified reference and both negative controls."""
    previous = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in previous["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    head = capture("git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}", cwd=sdk)
    # A review fix can be several commits above the original comparison base.
    base = baseline + "^{commit}" if baseline else head + "^"
    parent = capture("git", "rev-parse", "--verify", "--end-of-options", base, cwd=sdk)
    if parent == head:
        raise ValueError("The candidate and baseline must differ")
    revisions = {"parent": parent, "candidate": head}
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    if diagnose:
        options += ("-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "compare", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        def create(database):
            """Isolate each schedule and retain its name on setup or execution failure."""
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)

        if not diagnose:
            build(output / "conventional", "Conventional", benchmark=True)
        build(output / "workload", "Cohesive", benchmark=True)
        build(output / "scorer", "Cohesive")
        cases = {}
        for arm, commit in revisions.items():
            session.condition = arm
            archive = output / f"{arm}.tar"
            run("git", "archive", "-o", archive, commit, "Directory.Build.props", "src", cwd=sdk)
            source = output / f"{arm}-sdk"
            source.mkdir()
            run("tar", "-xf", archive, cwd=source)
            adapter = source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
            grade = output / f"{arm}-grade"
            compile_sdk(grade, output / "scorer", adapter)
            compile_sdk(output / arm, output / "workload", adapter)
            for mode in ("reference", "drop-type", "drop-move"):
                name = mode.replace("-", "_")
                database = f"{arm}_{name}"
                create(database)
                log = grade / f"{name}.log"
                pilot.run_scorer(session, port, grade, database, log, mode)
                result = read_json(log)
                if result != previous["cases"]["cohesive_" + name]:
                    raise pilot.VerdictError(database, str(result))
                cases[database] = result
                print(database, flush=True)

        observations = []
        # Instrument only the SDK pair, once in each order. Do not mix traced
        # processes with the six uninstrumented timing rounds.
        arms = tuple(revisions) if diagnose else ("conventional", *revisions)
        for index, order in enumerate(permutations(arms)):
            for arm in order:
                database = arm + str(index)
                create(database)
                if diagnose:
                    log = output / f"{database}.log"
                    pilot.run_scorer(session, port, output / arm, database, log, "--diagnose")
                    data = dict(samples=read_json(log))
                else:
                    data = sample(output / arm, session.port, port, database)
                observations.append(dict(arm=arm, round=index, **data))
                print(database, flush=True)
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), revisions=revisions,
                            host=[platform.system(), platform.release(), platform.machine()], cases=cases,
                            inputs={path: sha(HERE / path) for path in
                                    ("compare.py", "benchmark.py", "benchmark/Program.cs", "qualified.json")},
                            diagnostics=diagnose, runs=observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--baseline", help="Explicit comparison revision (defaults to the candidate parent)")
    parser.add_argument("--diagnose", action="store_true", help="collect driver calls and PostgreSQL costs separately")
    args = parser.parse_args()
    compare(args.output.resolve(), args.sdk.resolve(), args.revision, args.baseline, diagnose=args.diagnose)
