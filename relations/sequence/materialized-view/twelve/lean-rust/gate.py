"""Replay the original Lean/Rust scorer with the release CLI before any timings."""
import argparse
import os
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture
from run import HERE, LOGGING, checked, inputs, pilot, stage


def qualify(sdk, release, output):
    """Require exact source, artifact, observer and verdict agreement on fresh databases."""
    build = read_json(release / "release.json")
    cli = release / "rust/target/release/cohesive-runtime"
    baseline = read_json(HERE / "report.json")
    reference = baseline["conditions"]
    if (not baseline["passed"] or build["qualification"] != checked(sdk)
            or build["qualification"]["archive"] != reference["build"]["archive"]
            or sha(cli) != build["cli"] or inputs() != reference["inputs"]):
        raise ValueError("Requalify changed SDK or scorer")
    with verification_run(output, "release", pilot.VerdictError, server_args=LOGGING) as session:
        folder = output / "candidate"
        staged = stage(folder, sdk)
        if staged != reference["staged"]:
            raise ValueError("Changed model or scorer")
        cases = {}
        with pilot.mongo(session) as (port, image), patch.dict(os.environ, MV_HOST=str(cli)):
            for mode, expected in reference["cases"].items():
                session.condition = mode
                database = mode.replace("-", "_")
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
                path = folder / f"{mode}.log"
                pilot.run_scorer(session, port, folder, database, path, mode)
                cases[mode] = read_json(path)
                if cases[mode] != expected:
                    raise pilot.VerdictError(mode, str(cases[mode]))
        session.report(dict(release=build, staged=staged, cases=cases, mongoImageId=image))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("sdk", "release", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    qualify(args.sdk.resolve(), args.release.resolve(), args.output.resolve())
