"""Qualify and measure the published PostgreSQL source lookup option against grouped storage."""
import argparse
from pathlib import Path

from compare import BASE, HERE, build, compile_sdk, group_dependencies, pilot
from reference_scale import harness
from scale_cycles import paired_steps
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

REVISION = "2a5dbb0dc7247e0d0678fcffe60b700263e96e1f"


def prepare(session, port, output, sdk):
    """Compile one SDK archive and require both bindings to match the frozen scorer and controls."""
    qualification = read_json(HERE / "qualified.json")
    if not qualification["passed"]:
        raise ValueError("Missing reference qualification")
    for path, digest in qualification["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    archive = output / "sdk.tar"
    run("git", "archive", "-o", archive, REVISION, "Directory.Build.props", "src", cwd=sdk)
    run("tar", "-xf", archive, "-C", output)
    adapter = output / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
    grade = output / "grade"
    workload = output / "workload"
    for template in (grade, workload):
        build(template, "Cohesive", benchmark=template == workload)
        group_dependencies(template)
    harness(workload, False)
    cases = {}
    bindings = {}
    for arm in ("grouped", "source"):
        session.condition = arm
        if arm == "source":
            for template in (grade, workload):
                substitute(template / "references/Cohesive.cs",
                           (".GroupDependenciesByRoot()", ".GroupDependenciesByRoot().UseSourceLookups()"))
        bindings[arm] = sha(grade / "references/Cohesive.cs")
        if bindings[arm] != sha(workload / "references/Cohesive.cs"):
            raise ValueError("Qualification and measured binding differ")
        folder = output / (arm + "-checks")
        compile_sdk(folder, grade, adapter)
        compile_sdk(output / arm, workload, adapter)
        for mode in ("reference", "drop-type", "drop-move"):
            name = mode.replace("-", "_")
            database = arm + "_" + name
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            log = folder / (name + ".log")
            pilot.run_scorer(session, port, folder, database, log, mode)
            result = read_json(log)
            if result != qualification["conditions"]["cases"]["cohesive_" + name]:
                raise pilot.VerdictError(database, str(result))
            cases[database] = result
            print(database, result, flush=True)
    return cases, bindings


def measure(output, sdk):
    """Alternate verified rebuilds and cycles and retain SQL counters with deduplicated text."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "indexed", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        cases, bindings = prepare(session, port, output, sdk)
        runs = paired_steps(session, port, output, ("grouped", "source"))
        statements = {}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    sql = cost.pop("query")
                    cost["statement"] = statements.setdefault(sql, len(statements))
        paths = ("indexed_sources.py", "reference_scale.py", "scale_cycles.py", "ScaleCycles.cs",
                 "Scale.cs", "RebuildCosts.cs", "qualified.json", "compare.py", "child_latency.py",
                 "qualify.py", "typescript_compare.py")
        session.report(dict(revision=REVISION, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            cases=cases, bindings=bindings, inputs={p: sha(HERE / p) for p in paths},
                            statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
