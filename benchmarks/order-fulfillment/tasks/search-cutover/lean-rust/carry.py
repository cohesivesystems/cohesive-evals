"""Export the completed historical branch from the common SDK after all predecessor checks."""
import argparse
from pathlib import Path
import sys

from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4] / "benchmarks/lean-rust"))
from common import select

builder, entry = select("history")
sys.path.insert(0, str(entry.parent))
from run import checked, compile_models, exercise, export_model, history, ranked


def carry(build, out):
    """Fork the successful original import, excluding the fault-injected retry database."""
    checked(build)
    compile_models(build)
    run("lake", "build", "Examples.History", cwd=build / "lean", timeout=600)
    export_model(build, entry.parent / "History.lean")
    with verification_run(out, "lean-history", ranked.WrongObservation) as session:
        prior = exercise(session, build)
        result = history(session, build, prior)
        dump = out / "completed.dump"
        run("docker", "exec", session.container, "pg_dump", "-U", "postgres", "-Fc",
            "-f", "/tmp/completed.dump", "completed")
        run("docker", "cp", session.container + ":/tmp/completed.dump", dump)
        session.report(dict(ranked=prior, history=result, database=sha(dump)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    carry(args.build.resolve(), args.output.resolve())
