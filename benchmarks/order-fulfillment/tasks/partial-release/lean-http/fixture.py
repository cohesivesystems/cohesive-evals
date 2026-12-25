"""Build the shipping contract on the pinned SDK without a Rust shipping adapter."""
import argparse
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import sha

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lean-rust"))
import release
from release import lifecycle, prepare, project

PIN = "63a812b365f0948f492720e2ae33820d909e4b5d"


def hashes(folder):
    """Bind the compiled fixture to the two source overlays and the HTTP declarations."""
    inherited = [lifecycle.HERE / name for name in (*lifecycle.SOURCES, "baseline.patch", "lifecycle.py")
                 if name != "shipping.rs"]
    inherited.extend(release.HERE / name for name in ("release.patch", "release.py", "Allowance.lean"))
    return {str(p.relative_to(release.CASE)): sha(p) for p in inherited} | {
        name: sha(HERE / name) for name in ("fixture.py", "Http.lean", "http.patch")
    } | {name: sha(folder / name) for name in ("offline.cohesive", "sequences")}


def install(source, build):
    """Reuse domain, offline driver and seed changes. Leave the SDK's HTTP host intact."""
    main = source / "rust/examples/fulfillment/main.rs"
    original = sha(main)
    for name, destination in lifecycle.SOURCES.items():
        if name != "shipping.rs":
            shutil.copyfile(lifecycle.HERE / name, source / destination)
    for patch in (lifecycle.HERE / "baseline.patch", release.HERE / "release.patch"):
        build(source, "git", "apply", "--no-index", "--exclude=lean/Examples/Benchmark.lean",
              "--exclude=rust/examples/fulfillment/main.rs",
              "--exclude=rust/examples/fulfillment/shipping.rs", patch)
    shutil.copyfile(release.HERE / "Allowance.lean", source / "lean/Examples/Shared/Allowance.lean")
    shutil.copyfile(HERE / "Http.lean", source / "lean/Examples/Shared/Http.lean")
    build(source, "git", "apply", "--no-index", HERE / "http.patch")
    if original != sha(main) or main.with_name("shipping.rs").exists():
        raise ValueError("Shipping must use the pinned generic HTTP host")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare.prepare(args.repo.resolve(), args.output.resolve(), sys.modules[__name__])
