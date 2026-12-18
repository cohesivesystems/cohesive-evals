"""Build the two inherited shipping bindings and the new dispatch projection from a clean SDK."""

import argparse
import json
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "remainder/lean-rust"
SDK = "bfdbe52dc1081e4e4a48bec44c399fcee80bb5c0"
MODES = {"Transactional": "transactional", "Bounded": {"asynchronous": {"bounded": 3000}}}
sys.path[:0] = [str(PREVIOUS), str(HERE.parents[1] / "ranked/lean-rust")]
from prepare import build_from
from probe import export_model


def prepare(repo, build):
    """Use the partial-release parent, without the cancellation schema or migration."""
    info = build_from(repo, build, SDK)
    lean = build / "lean"
    shutil.copyfile(PREVIOUS / "Parent.lean", lean / "Examples/EvalOrder.lean")
    shutil.copyfile(PREVIOUS / "Shipping.lean", lean / "Examples/Shipping.lean")
    source = HERE / "Dispatch.lean"
    shutil.copyfile(source, lean / "Examples/Dispatch.lean")
    run("lake", "build", "Examples.Dispatch", cwd=lean, timeout=600)
    info["dispatch"] = sha(source)
    info["entries"] = {}
    baseline = None
    for name, policy in MODES.items():
        entry = HERE / f"{name}.lean"
        export_model(build, entry)
        artifact = build / f"{name}.cohesive"
        model = json.loads(artifact.read_text())["model"]
        if model["publications"][0].pop("maintenance") != policy:
            raise ValueError(f"Unexpected maintenance policy for {name}")
        if baseline is not None and model != baseline:
            raise ValueError("Dispatch deployments differ beyond the maintenance policy")
        baseline = model
        info["entries"][name] = sha(entry)
        info["models"][name] = sha(artifact)
    dump(build / "build.json", info)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.build.resolve())
