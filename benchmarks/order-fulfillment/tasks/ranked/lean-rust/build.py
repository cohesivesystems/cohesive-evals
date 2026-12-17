"""Build one clean SDK revision for ranked picking and the three Load Search checkpoints."""
import argparse
from pathlib import Path
import sys

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
SDK = "8ea91ee946424c2199ca2ff37b8f0f5e96258dc9"
COMPILER = "rust/target/debug/cohesive"
sys.path.insert(0, str(HERE.parents[1] / "remainder/lean-rust"))
from adapter import validate
from prepare import build_from


def checked(build):
    """Require a matching archive, binaries, retained declarations and deployment digests."""
    info = validate(build, SDK)
    if info["compiler"] != sha(build / COMPILER):
        raise ValueError("Compiler changed")
    return info


def prepare(repo, build):
    """Extract only committed inputs, build the runtime and compiler and record provenance."""
    info = build_from(repo, build, SDK)
    run("cargo", "build", "--locked", "--features", "databases", "--bin", "cohesive",
        cwd=build / "rust", timeout=900)
    info["compiler"] = sha(build / COMPILER)
    dump(build / "build.json", info)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.build.resolve())
