"""Dispatch the paired repair experiment only after confirming the same incident on each input."""
import argparse
import asyncio
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from participant import files
from reader import HERE, assignment, attempt, launch, original, prepare
from repair_grade import REPAIR, fixture, mutate


def stage(folder, cell, runtime, calibration):
    """Reuse the reader project and replace its sole implementation with the calibrated defect."""
    work, _, image, mounts, inputs, filename = prepare(folder, cell, runtime, calibration)
    source = original(cell)
    text = mutate(source)
    (work / filename).write_text(text)
    (folder / ("initial" + source.suffix)).write_text(text)
    inputs.update(files(work))
    request = (REPAIR / "task.md").read_text().replace("FILE", filename)
    return work, request, image, mounts, inputs, filename


def controls(root):
    """Check clean success and exact stale lists independently of the submitted diagnoses."""
    results = {}
    for block in assignment():
        for cell in block:
            broken = fixture(root, cell)
            source = original(cell)
            if broken.read_text() != mutate(source):
                raise ValueError(f"Unexpected mutation at {broken}")
            if sha(source) in results:
                continue
            pair = {}
            for variant, path in (("broken", broken), ("clean", source)):
                grade = read_json(broken.parent / (cell["arm"] + "-" + variant) / "grade.json")
                if grade["source"] != sha(path) or grade["arm"] != cell["arm"]:
                    raise ValueError(f"Incorrect calibration input at {path}")
                pair[variant] = grade
            if (pair["clean"]["kind"] != "passed" or pair["broken"]["kind"] != "behavior"
                    or pair["broken"]["verdicts"]["reason"] != "regression step 1: 12|2|/12|2|2"):
                raise ValueError(pair)
            results[sha(source)] = pair
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "runtime", "calibration", "binary"):
        parser.add_argument(arg, type=lambda path: Path(path).resolve())
    parser.add_argument("--slot", type=int, nargs=2)
    args = parser.parse_args()
    if args.slot:
        block, slot = args.slot
        asyncio.run(attempt(args, assignment()[block][slot], stage))
    else:
        controls(args.root)
        launch(args, HERE / "repair_run.py")
