"""Build the release-quantity evolution from the v1 checkpoint and its pinned SDK."""
import argparse
from importlib import import_module
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import sha

HERE = Path(__file__).resolve().parent
CASE = HERE.parents[2]
prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
lifecycle = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.lifecycle")
project = lifecycle.project


def hashes(folder):
    """Include both layers of application source and both executable projections."""
    return lifecycle.hashes(folder) | {
        name: sha(HERE / name) for name in ("Allowance.lean", "release.patch", "release.py")
    }


def install(source, build):
    """Change the application before compiling either interpretation."""
    lifecycle.install(source, build)
    build(source, "git", "apply", "--no-index", HERE / "release.patch")
    shutil.copyfile(HERE / "Allowance.lean", source / "lean/Examples/Shared/Allowance.lean")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare.prepare(args.repo.resolve(), args.output.resolve(), sys.modules[__name__])
