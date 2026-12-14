"""Measure two logged dependency layouts on a fresh, validated #741 Load Search build."""
import argparse
import json
import subprocess
from pathlib import Path

from compare import BASE, HERE, build, compile_sdk, pilot
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

BASELINE = "67f325e72d4f7d510d8beb7eab20042f6b0175bb"


def measure(output, sdk):
    """Compile the pinned SDK and keep SQL execution errors distinct from failed invariants."""
    baseline = read_json(HERE / "scan-comparison.json")["conditions"]["revisions"]["candidate"]
    if baseline != BASELINE:
        raise ValueError("The scan comparison must identify the pinned #741 baseline")
    qualification = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in qualification["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "dependency", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        build(output / "workload", "Cohesive", benchmark=True)
        archive = output / "sdk.tar"
        run("git", "archive", "-o", archive, BASELINE, "Directory.Build.props", "src", cwd=sdk)
        run("tar", "-xf", archive, cwd=output)
        adapter = output / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
        compile_sdk(output / "reference", output / "workload", adapter)
        session.condition = "fixture"
        capture("docker", "exec", session.container, "createdb", "-U", "postgres", "fixture")
        pilot.run_scorer(session, port, output / "reference", "fixture", output / "fixture.log")
        session.condition = "storage"
        with (output / "psql.log").open("w") as log:
            result = run("docker", "exec", "-i", session.container, "psql", "-XqAt", "-U", "postgres",
                         "-d", "fixture", "-v", "ON_ERROR_STOP=1", text=True, stdout=subprocess.PIPE, stderr=log,
                         input=(HERE / "dependencies.sql").read_text())
        observations = json.loads(result.stdout)
        for check, passed in observations["checks"].items():
            if passed is not True:
                raise pilot.VerdictError(check, str(observations["checks"]))
        files = ("dependencies.py", "dependencies.sql", "compare.py", "benchmark/Program.cs",
                 "qualified.json", "scan-comparison.json")
        inputs = {path: sha(HERE / path) for path in files}
        session.report(dict(revision=BASELINE, inputs=inputs, mongoImageId=image, **observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
