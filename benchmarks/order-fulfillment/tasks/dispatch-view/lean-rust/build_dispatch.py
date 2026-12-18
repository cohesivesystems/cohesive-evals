"""Build the two inherited shipping bindings and the new dispatch projection from a clean SDK."""

import argparse
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "remainder/lean-rust"
SDK = "ada70879030a09b963060bb78912fa6420842497"
sys.path[:0] = [str(PREVIOUS), str(HERE.parents[1] / "ranked/lean-rust")]
from prepare import build_from
from probe import export_model


def prepare(repo, build):
    """Use the partial-release parent, without the cancellation schema or migration."""
    info = build_from(repo, build, SDK)
    lean = build / "lean"
    shutil.copyfile(PREVIOUS / "Parent.lean", lean / "Examples/EvalOrder.lean")
    shutil.copyfile(PREVIOUS / "Shipping.lean", lean / "Examples/Shipping.lean")
    run("lake", "build", "Examples.Shipping", cwd=lean, timeout=600)
    entry = HERE / "Dispatch.lean"
    export_model(build, entry)
    info["dispatch"] = sha(entry)
    info["models"]["Dispatch"] = sha(build / "Dispatch.cohesive")
    dump(build / "build.json", info)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.build.resolve())
