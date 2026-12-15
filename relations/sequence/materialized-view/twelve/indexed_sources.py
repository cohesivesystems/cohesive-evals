"""Qualify and measure the published PostgreSQL source lookup option across layouts or revisions."""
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


def adapter_project(output, sdk, revision):
    """Extract a clean, isolated project tree for each distinct SDK revision."""
    folder = output / revision
    folder.mkdir()
    archive = folder / "sdk.tar"
    run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
    run("tar", "-xf", archive, "-C", folder)
    return folder / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"


def prepare(session, port, output, sdk, revisions):
    """Compile isolated SDKs and require both bindings to match the frozen scorer and controls."""
    qualification = read_json(HERE / "qualified.json")
    if not qualification["passed"]:
        raise ValueError("Missing reference qualification")
    for path, digest in qualification["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    adapters = {rev: adapter_project(output, sdk, rev) for rev in dict.fromkeys(revisions.values())}
    grade = output / "grade"
    workload = output / "workload"
    for template in (grade, workload):
        build(template, "Cohesive", benchmark=template == workload)
        group_dependencies(template)
    harness(workload, False)
    cases = {}
    bindings = {}
    # When comparing revisions, enable source routing once before compiling either arm.
    source_enabled = False
    for arm, revision in revisions.items():
        adapter = adapters[revision]
        session.condition = arm
        if arm != "grouped" and not source_enabled:
            source_enabled = True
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


def measure(output, sdk, candidate, baseline=REVISION):
    """Alternate verified rebuilds and cycles and retain SQL counters with deduplicated text."""
    parent = capture("git", "rev-parse", "--verify", "--end-of-options", baseline + "^{commit}", cwd=sdk)
    revisions = {"grouped": parent, "source": parent}
    if candidate:
        commit = capture("git", "rev-parse", "--verify", "--end-of-options", candidate + "^{commit}", cwd=sdk)
        if commit == parent:
            raise ValueError("Choose a distinct candidate revision")
        revisions = {"parent": parent, "candidate": commit}
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "indexed", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        cases, bindings = prepare(session, port, output, sdk, revisions)
        runs = paired_steps(session, port, output, tuple(revisions))
        statements = {}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    sql = cost.pop("query")
                    cost["statement"] = statements.setdefault(sql, len(statements))
        paths = ("indexed_sources.py", "reference_scale.py", "scale_cycles.py", "ScaleCycles.cs",
                 "Scale.cs", "RebuildCosts.cs", "qualified.json", "compare.py", "child_latency.py",
                 "qualify.py", "typescript_compare.py")
        session.report(dict(revisions=revisions, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            cases=cases, bindings=bindings, inputs={p: sha(HERE / p) for p in paths},
                            statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--baseline", default=REVISION, help="SDK commit for the baseline arm")
    parser.add_argument("--candidate", help="Compare source lookups on both the baseline and this SDK commit")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.candidate, args.baseline)
