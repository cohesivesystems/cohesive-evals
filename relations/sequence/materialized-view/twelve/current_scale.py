"""Qualify and compare the current concurrent Load Search reference with conventional C#."""
import argparse
from pathlib import Path
import shutil

from indexed_sources import BASE, HERE, adapter_project, build, compile_sdk, pilot
from reference_scale import harness
from scale_cycles import paired_steps
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

REVISION = "0e36a285babc18c475095422125cfccd0816e829"
REFERENCE = "references/current/Cohesive.cs"


def stage(output, adapter, arm, benchmark):
    """Build the same reference for qualification and timing with the appropriate verifier."""
    name = arm.lower() + ("" if benchmark else "-checks")
    folder = output / name
    conventional = arm == "Conventional"
    template = folder if conventional else output / (name + "-template")
    build(template, arm, benchmark=benchmark)
    if benchmark:
        harness(template, conventional)
    else:
        # MongoDB command callbacks can now arrive concurrently. Serialize only evidence writes.
        substitute(template / "scorer/Probe.cs", ("Facilities.Add(", "lock (Facilities) Facilities.Add("))
    if conventional:
        pilot.build_locked(folder, arm)
    else:
        shutil.copy(HERE / REFERENCE, template / "references/Cohesive.cs")
        compile_sdk(folder, template, adapter)
    return folder


def prepare(session, port, output, sdk):
    """Check frozen fixture hashes and require both references to detect both dropped changes."""
    original = read_json(HERE / "qualified.json")
    if not original["passed"]:
        raise ValueError("Missing baseline qualification")
    for path, digest in original["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Changed fixture {path}")
    pilot.verify_packages()
    adapter = adapter_project(output, sdk, REVISION)
    cases = {}
    for arm in ("Conventional", "Cohesive"):
        session.condition = "build"
        checks = stage(output, adapter, arm, False)
        workload = stage(output, adapter, arm, True)
        source = Path("references") / (arm + ".cs")
        if sha(checks / source) != sha(workload / source):
            raise ValueError("Qualification and workload bindings differ")
        for mode in ("reference", "drop-type", "drop-move"):
            database = f"{arm}_{mode}".lower().replace("-", "_")
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            log = checks / (mode + ".log")
            pilot.run_scorer(session, port, checks, database, log, mode)
            result = read_json(log)
            if result != original["conditions"]["cases"][database]:
                raise pilot.VerdictError(database, str(result))
            cases[database] = result
            print(database, result, flush=True)
    return cases


def measure(output, sdk):
    """Alternate verified builds and changes on each distribution and intern statement text."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "currentrefs", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        cases = prepare(session, port, output, sdk)
        try:
            runs = paired_steps(session, port, output, ("conventional", "cohesive"))
        except RuntimeError as error:
            for log in output.glob("*.log"):
                detail = log.read_text()
                if "System.IO.InvalidDataException:" in detail:
                    raise pilot.VerdictError("write set or document mismatch", detail) from error
            raise
        statements = {}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    sql = cost.pop("query")
                    cost["statement"] = statements.setdefault(sql, len(statements))
        paths = ("current_scale.py", "reference_scale.py", "indexed_sources.py", "scale_cycles.py",
                 "ScaleCycles.cs", "Scale.cs", "RebuildCosts.cs", "child_latency.py", "compare.py",
                 "qualify.py", "typescript_compare.py", "qualified.json", "references/Conventional.cs", REFERENCE)
        session.report(dict(revision=REVISION, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            cases=cases, inputs={p: sha(HERE / p) for p in paths},
                            statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
