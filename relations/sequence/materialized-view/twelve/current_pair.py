"""Compare two SDK commits with the same qualified four-provider binding and 100K workload."""
import argparse
from pathlib import Path

from current_scale import BASE, HERE, REFERENCE, stage
from indexed_sources import adapter_project, pilot
from scale_cycles import paired_steps
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def prepare(session, port, output, sdk, revisions, baseline):
    """Recheck both published SDKs against the fixed reference verdicts before collecting timings."""
    cases = {}
    for arm, revision in revisions.items():
        session.condition = "build"
        adapter = adapter_project(output, sdk, revision)
        root = output / revision
        # Integrated SDK projects also import the package guide build target.
        archive = root / "targets.tar"
        run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
        run("tar", "-xf", archive, "-C", root)
        checks = stage(root, adapter, "Cohesive", False, False)
        workload = stage(root, adapter, "Cohesive", True, False)
        for folder in (checks, workload):
            if sha(folder / "references/Cohesive.cs") != baseline["inputs"][REFERENCE]:
                raise ValueError("Changed current reference")
        workload.rename(output / arm)
        for mode in ("reference", "drop-type", "drop-move"):
            key = mode.replace("-", "_")
            database = f"{arm}_{key}"
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            log = checks / (mode + ".log")
            pilot.run_scorer(session, port, checks, database, log, mode)
            result = read_json(log)
            if result != baseline["cases"]["cohesive_" + key]:
                raise pilot.VerdictError(database, str(result))
            cases[database] = result
            print(database, result, flush=True)
    return cases


def measure(output, sdk, parent, candidate):
    """Run paired histories on fresh stores. Statement IDs refer to the frozen reference report."""
    original = read_json(HERE / "current-overlap.json")
    qualified = read_json(HERE / "qualified.json")
    if not original["passed"] or not qualified["passed"]:
        raise ValueError("Missing qualification")
    baseline = original["conditions"]
    for base, inputs in ((BASE, qualified["conditions"]["inputs"]), (HERE, baseline["inputs"])):
        for path, digest in inputs.items():
            if sha(base / path) != digest:
                raise ValueError(f"Changed input {path}")
    revisions = {arm: capture("git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}", cwd=sdk)
                 for arm, ref in (("parent", parent), ("candidate", candidate))}
    if revisions["parent"] == revisions["candidate"]:
        raise ValueError("Choose two distinct SDK commits")
    pilot.verify_packages()
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "currentpair", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        cases = prepare(session, port, output, sdk, revisions, baseline)
        runs = paired_steps(session, port, output, tuple(revisions))
        # Reject a change in SQL shape rather than silently comparing a different physical plan.
        statements = {sql: i for i, sql in enumerate(baseline["statements"])}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    cost["statement"] = statements[cost.pop("query")]
        paths = ("current_pair.py", "current-overlap.json", REFERENCE)
        session.report(dict(revisions=revisions, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("parent")
    parser.add_argument("candidate")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.parent, args.candidate)
