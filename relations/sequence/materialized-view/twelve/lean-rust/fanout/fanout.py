"""Build the resident worker and validate the physical grouped cursor against the frozen scorer."""
import argparse
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import sha

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "incremental"))
sys.path.insert(0, str(BASE / "acquisition"))
import benchmark
import qualify_batch as batch

SDK = "7dd392e62e254fc33743b5104aa8d00ffaea6f1b"


def grouped_bridge():
    """Observe the actual declaration, FETCH counts and compound document writes."""
    source = batch.observer("grouped")
    marker = "                var input = sql switch"
    return batch.run.replace(source, marker, (HERE / "Cursor.cs.inc").read_text() + marker)


def logical(events):
    """Compare observed page contents and bounds across keyset and portal traversal."""
    return [{key: value for key, value in event.items() if key != "cursors" or "reverse" not in event}
            for event in normalize(events)]


normalize = batch.comparable


def qualify(mode, out):
    """Retain all prior checks except keyset parameters on the grouped cursor route."""
    inputs = batch.run.inputs()
    for path in (Path(__file__).resolve(), HERE / "Cursor.cs.inc"):
        inputs[str(path.relative_to(BASE.parents[4]))] = sha(path)
    bridge = grouped_bridge() if mode == "grouped" else batch.observer(mode)
    compare = logical if mode == "grouped" else normalize
    with (patch.object(batch.run, "inputs", return_value=inputs),
          patch.object(batch, "observer", return_value=bridge),
          patch.object(batch, "comparable", compare)):
        benchmark.qualify(mode, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["build", "indexed", "grouped"])
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    # Reuse the prior worker, isolation assertions, debug and release gates.
    with patch.object(benchmark, "SDK", SDK), patch.object(benchmark, "batch", batch, create=True):
        if args.step == "build":
            benchmark.prepare(args.repo.resolve(), args.output.resolve())
        else:
            qualify(args.step, args.output.resolve())
