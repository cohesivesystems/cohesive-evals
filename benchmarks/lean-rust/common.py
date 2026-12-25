"""Requalify existing reference probes against one committed SDK, preserving historical pins."""
import argparse
from importlib import import_module
from pathlib import Path
import runpy
import sys

SDK = "17dd04848f29494ea264629792417e5f7957ff02"
ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "benchmarks/order-fulfillment/tasks"
SEARCH = ROOT / "relations/sequence"
MV = SEARCH / "materialized-view"
RANKED = TASKS / "ranked/lean-rust"
DISPATCH = TASKS / "dispatch-view/lean-rust"
# Each invocation runs in its own process. Bind the selected builder before
# loading its consumer so the original digest and revision checks still run.
PROBES = {
    "remainder": (TASKS / "remainder/lean-rust", "prepare", TASKS / "remainder/lean-rust/qualify.py"),
    "history": (RANKED, "build", TASKS / "historical/lean-rust/run.py"),
    "search": (RANKED, "build", SEARCH / "lean-rust/probe.py"),
    "dispatch": (DISPATCH, "build_dispatch", DISPATCH / "run.py"),
    "materialized": (MV / "lean-rust", "prepare", MV / "lean-rust/probe.py"),
    "twelve": (MV / "twelve/lean-rust", "build", MV / "twelve/lean-rust/run.py"),
}


def select(probe, revision=SDK):
    """Select the matching archive builder and entry point before importing the verifier."""
    directory, module, entry = PROBES[probe]
    sys.path.insert(0, str(directory))
    builder = import_module(module)
    builder.SDK = revision
    return builder, entry


def main():
    """Build a disposable SDK or run a verifier against that same revision, forwarding its options."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", choices=PROBES)
    parser.add_argument("build", type=Path)
    parser.add_argument("--prepare", type=Path, metavar="REPO")
    args, rest = parser.parse_known_args()
    builder, entry = select(args.probe)
    if args.prepare:
        if rest:
            parser.error("Unexpected build options")
        if args.probe == "remainder":
            parser.error("Use the history build for remainder")
        builder.prepare(args.prepare.resolve(), args.build.resolve())
        return
    sys.path.insert(0, str(entry.parent))
    if args.probe in ("search", "materialized", "twelve"):
        from observations import score, twelve
        if len(rest) != 1:
            parser.error("Expected one output path")
        output = Path(rest[0]).resolve()
        if args.probe == "twelve":
            twelve(entry.parent, args.build.resolve(), output)
        else:
            score(args.probe, entry.parent, args.build.resolve(), output)
        return
    sys.argv = [str(entry), str(args.build), *rest]
    runpy.run_path(str(entry), run_name="__main__")


if __name__ == "__main__":
    main()
