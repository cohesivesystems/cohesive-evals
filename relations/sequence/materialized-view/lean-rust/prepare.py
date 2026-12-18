"""Build the pinned database-enabled Lean/Rust SDK for materialized Load Search."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import dump
from cohesive_evals.lean_rust import build_runtime
from cohesive_evals.runtime import run

SDK = "aceda688b765f39e394b2e8e31f28ebd6af3bf92"


def prepare(repo, build):
    """Compile the toolchain and Lean modules in an isolated archive before scoring."""
    record = build_runtime(repo, build, SDK, compiler=True)
    run("lake", "build", "Cohesive", cwd=build / "lean", timeout=600)
    dump(build / "build.json", record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.build.resolve())
