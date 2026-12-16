"""Dispatch paired readers only after every complete blind case reproduces its assigned symptoms."""
import argparse
import asyncio
from pathlib import Path

from blind.design import expected
from blind_grade import BLIND, CASES, fixture, inject, observe
from cohesive_evals.evidence import read_json, sha
from participant import files
from reader import HERE, assignment, attempt, launch, original, prepare


def stage(folder, cell, runtime, calibration):
    """Give identical symptom reports and offline project structure to clean and faulty inputs."""
    work, _, image, mounts, inputs, filename = prepare(folder, cell, runtime, calibration)
    source = original(cell)
    text = inject(source, CASES[cell["arm"]][cell["trial"] - 1])
    (folder / ("initial" + source.suffix)).write_text(text)
    (work / filename).write_text(text)
    inputs.update(files(work))
    return work, (BLIND / "task.md").read_text().replace("FILE", filename), image, mounts, inputs, filename


def controls(root):
    """Reject unverified inputs, failed builds and masked second defects."""
    cases = {}
    for block in assignment():
        for cell in block:
            source = original(cell)
            if sha(source) in cases:
                continue
            directory = fixture(root, cell)
            arm = cell["arm"]
            assigned = CASES[arm][cell["trial"] - 1]
            pair = dict(labels=assigned)
            for variant, labels in (("clean", ()), ("input", assigned)):
                path = directory / (variant + source.suffix)
                grade = read_json(directory / variant / "grade.json")
                if (path.read_text() != inject(source, labels) or grade["source"] != sha(path)
                        or grade["arm"] != arm or observe(grade) != expected(labels)
                        or grade["kind"] != ("behavior" if labels else "passed")):
                    raise ValueError(f"Uncalibrated case {path}")
                pair[variant] = grade
            cases[sha(source)] = pair
    return cases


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
        launch(args, HERE / "blind_run.py")
