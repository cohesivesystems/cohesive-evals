"""Verify blind inputs, paired reader usage, real database observations and independent assertions."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from blind.design import LABELS, SEED, assertions, diagnose, expected, locations
from blind_grade import fixture, inject, observe
from blind_run import controls, stage
from budget import CALIBRATION
from collect import fingerprint
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import HOLDOUT
from evidence import reconcile
from participant import files
from reader import HERE, SEED as ORDER_SEED, assignment, folder_for, original
from reader_report import xml_commands
from repair_grade import EXTRA
from repair_report import checked_grade
from size import measure


def archive_case(directory, cell, pair, destination):
    """Save the exact participant input and require four single-fault replays on its original."""
    source = original(cell)
    supplied = directory / ("input" + source.suffix)
    target = destination / "inputs" / str(cell["trial"]) / (cell["arm"] + source.suffix)
    target.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(supplied, target)
    pair["filename"] = str(target.relative_to(destination))
    pair["sites"] = locations(supplied.read_text(), pair["labels"])
    pair["singles"] = {}
    for label in LABELS:
        single = directory / (label + source.suffix)
        record = checked_grade(directory / label, cell["arm"], single, pair["clean"]["images"], HOLDOUT + EXTRA)
        if (single.read_text() != inject(source, (label,)) or record["kind"] != "behavior"
                or observe(record) != expected((label,))):
            raise ValueError(f"Unverified isolated fault {single}")
        pair["singles"][label] = record


def score_answer(folder, row, pair):
    """Evaluate predictions and submitted assertions against the snapshots without assuming a repair."""
    try:
        answer = json.loads((folder / "answer.json").read_bytes())
    except (FileNotFoundError, ValueError, RecursionError):
        answer = None
    row["answer"] = answer
    if not isinstance(answer, dict):
        answer = {}
    supplied = observe(pair["input"])
    row["diagnosis"] = diagnose(answer, pair["sites"], supplied, row["source"] != row["initial"])
    singles = {key: observe(record) for key, record in pair["singles"].items()}
    row["regression"] = assertions(answer.get("tests"), observe(pair["clean"]), supplied, observe(row), singles)


def collect(root, runtime, calibration, destination):
    """Reconcile the preassigned grid, original files, fingerprints and final grades for every slot."""
    previous = read_json(HERE / "readers/results.json")
    if read_json(root / "assignment.json") != assignment():
        raise ValueError("Unexpected launch order")
    if (sha(runtime / "node-linux") != previous["node"]
            or fingerprint(files(runtime / "node/node_modules")) != previous["modules"]):
        raise ValueError("Different Node runtime")
    for arm, libraries in previous["libraries"].items():
        if files(calibration / ("new-" + arm) / "lib") != libraries:
            raise ValueError(f"SDK feed mismatch for {arm}")
    cases = controls(root)
    reverse = {name: read_json(root / name / "grade.json") for name in ("bounded", "oversized")}
    if (reverse["bounded"]["kind"] != "passed" or reverse["oversized"]["kind"] != "behavior"
            or reverse["oversized"]["verdicts"]["reason"] != "refresh bounds"):
        raise ValueError("Unexpected query classifier controls")
    runs = []
    for block, cells in enumerate(assignment(), 1):
        for slot, cell in enumerate(cells, 1):
            folder = folder_for(root, cell)
            source = original(cell)
            pair = cases[sha(source)]
            if "filename" not in pair:
                archive_case(fixture(root, cell), cell, pair, destination)
            with TemporaryDirectory() as tmp:
                _, request, image, _, inputs, _ = stage(Path(tmp), cell, runtime, calibration)
            supplied = destination / pair["filename"]
            baseline = (supplied.read_text(), request, inputs, image)
            output = destination / str(cell["trial"])
            output.mkdir(exist_ok=True)
            row = reconcile(folder, cell["provider"], cell["arm"], baseline, output, extra_checks=HOLDOUT + EXTRA)
            if row["gradeImages"] != pair["clean"]["images"] or row["initial"] != pair["input"]["source"]:
                raise ValueError(f"Inputs differ at {folder}")
            row.update(block=block, slot=slot, trial=cell["trial"], writer=cell["writer"], clean=sha(source),
                       original=str(source.relative_to(HERE)), filename=f'{cell["trial"]}/{row["filename"]}')
            # Keep the initial outcome even when the array-key observer changes the result.
            row["firstGrade"] = read_json(folder / "grade/grade.json")
            replay = checked_grade(folder / "replay", cell["arm"], destination / row["filename"],
                                   row["gradeImages"], HOLDOUT + EXTRA)
            row.update(kind=replay["kind"], verdicts=replay.get("verdicts"))
            if "exitCode" in replay:
                row["exitCode"] = replay["exitCode"]
            score_answer(folder, row, pair)
            if cell["provider"] == "gpt":
                row["xmlCommands"] = xml_commands(folder)
            runs.append(row)
    version, sizes = measure([destination / case["filename"] for case in cases.values()] +
                             [destination / row["filename"] for row in runs])
    for row in runs:
        row["before"] = sizes[destination / cases[row["clean"]]["filename"]]
        row["after"] = sizes[destination / row["filename"]]
    paths = ("blind_replay.py", "blind/Reverse.cs.txt", "../../scorer/Probe.cs", "blind_grade.py", "blind_run.py", "blind_report.py", "blind/design.py", "blind/task.md",
             "blind/Observe.cs.txt", "reader.py", "reader_report.py", "readers/results.json", "repair_grade.py",
             "repair/Recovery.cs.txt", "repair_report.py", "evidence.py", "evaluate.py", "size.py", "campaign.py",
             "Holdout.cs.txt", "../scorer/Program.cs", "../../pilot/grade.py", "../../pilot/collect.py",
             "../../pilot/author.py", "../Contract.cs")
    metadata = {key: previous[key] for key in ("controller", "node", "modules", "revisions", "replay")}
    dump(destination / "results.json", dict(**metadata, seed=SEED, orderSeed=ORDER_SEED, limit=CALIBRATION.limit,
         cloc=version, inputs={p: sha(HERE / p) for p in paths}, reverse=reverse, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration", "destination"):
        parser.add_argument(name, type=Path)
    collect(**vars(parser.parse_args()))
