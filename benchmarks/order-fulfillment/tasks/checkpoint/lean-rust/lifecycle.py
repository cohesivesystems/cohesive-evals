"""Build the v1 lifecycle projection alongside the pinned fulfillment deployment."""
import argparse
from importlib import import_module
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import sha

HERE = Path(__file__).resolve().parent
CASE = HERE.parents[2]
prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")

SOURCES = {
    "Shipping.lean": "lean/Examples/Shared/Shipping.lean",
    "Offline.lean": "lean/Examples/Offline.lean",
    "Http.lean": "lean/Examples/Shared/Http.lean",
    "sequences.rs": "rust/examples/sequences.rs",
}


def hashes(folder):
    """Require the application sources and offline outputs in addition to the G0 pins."""
    return {name: sha(HERE / name) for name in (*SOURCES, "baseline.patch", "lifecycle.py")} | {
        name: sha(folder / name) for name in ("offline.cohesive", "sequences")
    }


def install(source, build):
    """Apply the checkpoint to the example only, before any evaluator instrumentation."""
    build(source, "git", "apply", "--no-index", HERE / "baseline.patch")
    for name, destination in SOURCES.items():
        shutil.copyfile(HERE / name, source / destination)


def project(source, folder, cli, build):
    """Use the same Lean order module and locked Rust interpreter without a scheduler."""
    lean = source / "lean"
    build(lean, "lake", "build", "Examples.Offline")
    build(lean, cli, "build", "Examples/Offline.lean", folder / "offline.cohesive")
    target = source / "rust/target"
    build(source / "rust", "cargo", "build", "--locked", "--target-dir", target,
          "--example", "sequences")
    shutil.copy2(target / "debug/examples/sequences", folder / "sequences")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare.prepare(args.repo.resolve(), args.output.resolve(), sys.modules[__name__])
