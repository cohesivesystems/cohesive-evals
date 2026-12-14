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


def group_dependencies(template):
    """Opt a disposable candidate template into v4 without changing the frozen reference."""
    source = template / "references/Cohesive.cs"
    original = source.read_text()
    if original.count(".Open(name, Plan,") != 1 or sha(source) != sha(HERE / "references/Cohesive.cs"):
        raise ValueError("Expected the original typed Load Search binding")
    source.write_text(original.replace(".Open(name, Plan,", ".GroupDependenciesByRoot().Open(name, Plan,"))
    return sha(source)


def storage_counts(session, database, *, grouped, loads=512, stops=2):
    """Verify the physical layout and total memberships after the measured process exits."""
    keys = "sum(cardinality(keys))" if grouped else "count(*)"
    query = f"""select (select version from cohesive_root_schema), count(*), {keys}
                from cohesive_root_dependencies"""
    result = capture("docker", "exec", session.container, "psql", "-XAt", "-U", "postgres",
                     "-d", database, "-c", query)
    version, rows, memberships = map(int, result.split("|"))
    # Ten non-facility inputs plus one facility per load, a second on the
    # first 64, and one distinct lookup for every additional stop.
    expected = loads * (11 + stops - 2) + 64
    if (version, rows, memberships) != ((4, loads, expected) if grouped else (3, expected, expected)):
        raise pilot.VerdictError("dependency layout", result)
    return dict(version=version, rows=rows, memberships=memberships)


def schedule(arms, scale, diagnose):
    """Rotate the four shapes across rounds, giving each shape all six arm orders."""
    shapes = [(512, 2), (2048, 2), (512, 5), (2048, 5)] if scale else [(512, 2)]
    for index, order in enumerate(permutations(arms)):
        if diagnose and scale:
            # Pair both statistics policies and reverse their order on the second pass.
            for analyze in ((False, True) if index == 0 else (True, False)):
                for arm in order:
                    yield index, arm, 2048, 5, analyze
            continue
        offset = index % len(shapes)
        for loads, stops in shapes[offset:] + shapes[:offset]:
            for arm in order:
                yield index, arm, loads, stops, False


def compare(output, sdk, revision, baseline=None, *, diagnose=False, grouped=False, scale=False,
            sustained=False, grouped_baseline=False):
    """Gate all timings on matching the qualified reference and both negative controls."""
    previous = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in previous["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    head = capture("git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}", cwd=sdk)
    # A review fix can be several commits above the original comparison base.
    base = baseline + "^{commit}" if baseline else head + "^"
    parent = capture("git", "rev-parse", "--verify", "--end-of-options", base, cwd=sdk)
    # A matched SDK pair isolates the storage switch. Both layouts are checked after every run.
    if grouped_baseline and not grouped:
        raise ValueError("A grouped baseline requires a grouped candidate")
    if parent == head and grouped == grouped_baseline:
        raise ValueError("Identical SDK revisions require different storage layouts")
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
        configuration = {}
        if grouped_baseline:
            configuration["groupedBaseline"] = True
        for arm, commit in revisions.items():
            session.condition = arm
            archive = output / f"{arm}.tar"
            run("git", "archive", "-o", archive, commit, "Directory.Build.props", "src", cwd=sdk)
            source = output / f"{arm}-sdk"
            source.mkdir()
            run("tar", "-xf", archive, cwd=source)
            adapter = source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
            grade = output / f"{arm}-grade"
            if grouped and arm == ("parent" if grouped_baseline else "candidate"):
                # Switch the shared templates once, before compiling the first grouped arm.
                source = group_dependencies(output / "scorer")
                if group_dependencies(output / "workload") != source:
                    raise ValueError("Candidate scorer and benchmark bindings differ")
                configuration["groupedSource"] = source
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
        for index, arm, loads, stops, analyze in schedule(arms, scale, diagnose):
            database = arm + str(index)
            if scale:
                database += f"_{loads}_{stops}"
                if analyze:
                    database += "_analyze"
            create(database)
            grouped_store = grouped if arm == "candidate" else grouped_baseline and arm == "parent"
            if sustained:
                loads, stops = 2048, 5
                log = output / f"{database}.log"
                pilot.run_scorer(session, port, output / arm, database, log, "--sustained")
                data = read_json(log)
                if "failed" in data:
                    raise pilot.VerdictError(data["failed"], database)
                for phase in ("initial", "final"):
                    snapshot = data[phase]
                    if arm != "conventional":
                        rows = loads if grouped_store else 28736
                        if (snapshot["rows"], snapshot["memberships"]) != (rows, 28736):
                            raise pilot.VerdictError(f"{phase} dependency counts", database)
                data.update(loads=loads, stops=stops)
            elif diagnose:
                log = output / f"{database}.log"
                extra = ("--analyze" if analyze else "--no-analyze",) if scale else ()
                pilot.run_scorer(session, port, output / arm, database, log, "--diagnose", *extra)
                data = dict(samples=read_json(log))
            else:
                options = ("--scale", str(loads), str(stops)) if scale else ()
                data = sample(output / arm, session.port, port, database, *options)
                if scale:
                    data.update(loads=loads, stops=stops)
            if diagnose and scale:
                data.update(loads=loads, stops=stops, analyze=analyze)
            if (grouped or sustained) and arm != "conventional":
                data["storage"] = storage_counts(session, database, grouped=grouped_store,
                                                 loads=loads, stops=stops)
            observations.append(dict(arm=arm, round=index, **data))
            print(database, flush=True)
        inputs = ["compare.py", "benchmark.py", "benchmark/Program.cs", "qualified.json", "benchmark/Sustained.cs"]
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), revisions=revisions,
                            host=[platform.system(), platform.release(), platform.machine()], cases=cases,
                            inputs={path: sha(HERE / path) for path in inputs},
                            diagnostics=diagnose, runs=observations, **configuration))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--baseline", help="Explicit comparison revision (defaults to the candidate parent)")
    parser.add_argument("--diagnose", action="store_true", help="collect driver calls and PostgreSQL costs separately")
    parser.add_argument("--grouped", action="store_true", help="opt the candidate into grouped storage")
    parser.add_argument("--grouped-baseline", action="store_true", help="also use grouped storage on the baseline")
    parser.add_argument("--scale", action="store_true", help="measure four load and stop counts with --grouped")
    parser.add_argument("--sustained", action="store_true", help="reuse analyzed databases across update cycles")
    args = parser.parse_args()
    if args.sustained and (args.scale or args.diagnose):
        parser.error("--sustained excludes --scale and --diagnose")
    if args.grouped_baseline and not args.grouped:
        parser.error("--grouped-baseline requires --grouped")
    if args.scale and not args.grouped:
        parser.error("--scale requires --grouped")
    compare(args.output.resolve(), args.sdk.resolve(), args.revision, args.baseline, diagnose=args.diagnose,
            grouped=args.grouped, scale=args.scale, sustained=args.sustained, grouped_baseline=args.grouped_baseline)
