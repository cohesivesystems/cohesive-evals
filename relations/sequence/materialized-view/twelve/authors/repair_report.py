"""Reconcile incident reproduction, frozen diagnoses, implementation grades and regression replays."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from budget import CALIBRATION
from collect import fingerprint
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import HOLDOUT
from evidence import reconcile
from grade import classify
from participant import files
from reader import HERE, SEED, assignment, folder_for, original
from reader_report import xml_commands
from repair.scoring import diagnosis, mutation, regression
from repair_grade import EXTRA, REPAIR, fixture, participant_test
from repair_run import controls, stage
from size import measure


def checked_grade(path, arm, source, images, extra=HOLDOUT):
    """Require the precise code and grader images before interpreting a behavioral verdict."""
    record = read_json(path / "grade.json")
    if record["source"] != sha(source) or record["arm"] != arm or record["images"] != images:
        raise ValueError(f"Replay mismatch at {path}")
    if record["kind"] in ("behavior", "passed"):
        if classify(record["verdicts"], 7, extra)["kind"] != record["kind"]:
            raise ValueError(f"Incorrect schedule at {path}")
    return {k: v for k, v in record.items() if k not in ("arm", "images")}


def record_test(folder, arm, clean, broken, repaired, images):
    """Require separate executions even when the repair matches the original byte for byte."""
    steps = participant_test(folder)
    grades = {}
    if steps:
        for variant, source in (("clean", clean), ("broken", broken), ("repair", repaired)):
            grades[variant] = checked_grade(folder / ("test-" + variant), arm, source, images)
    return dict(grades=grades, scores=regression(steps, grades))


def collect(root, runtime, calibration, destination):
    """Verify assignments, feeds, incident snapshots, controller counters and frozen artifacts."""
    prior = read_json(HERE / "readers/results.json")
    if read_json(root / "assignment.json") != assignment():
        raise ValueError("Assignment changed")
    if (sha(runtime / "node-linux") != prior["node"]
            or fingerprint(files(runtime / "node/node_modules")) != prior["modules"]):
        raise ValueError("Node runtime changed")
    for arm, libraries in prior["libraries"].items():
        if files(calibration / ("new-" + arm) / "lib") != libraries:
            raise ValueError(f"SDK feed changed for {arm}")
    cases = controls(root)
    partial = {}
    for child, expected in zip(("TrackingEvent", "DispatchNote"), EXTRA, strict=True):
        record = read_json(root / child / "grade.json")
        if (record["source"] != sha(root / (child + ".cs")) or record["kind"] != "behavior"
                or record["verdicts"]["failed"] != expected):
            raise ValueError(f"Unexpected partial repair outcome for {child}")
        partial[child] = record
    runs = []
    for index, block in enumerate(assignment(), 1):
        for slot, cell in enumerate(block, 1):
            folder = folder_for(root, cell)
            arm = cell["arm"]
            source = original(cell)
            broken = fixture(root, cell)
            images = cases[sha(source)]["clean"]["images"]
            with TemporaryDirectory() as tmp:
                _, request, image, _, inputs, _ = stage(Path(tmp), cell, runtime, calibration)
            output = destination / str(cell["trial"])
            output.mkdir(parents=True, exist_ok=True)
            baseline = (broken.read_text(), request, inputs, image)
            row = reconcile(folder, cell["provider"], arm, baseline, output, extra_checks=HOLDOUT + EXTRA)
            if row["gradeImages"] != images:
                raise ValueError(f"Grader changed at {folder}")
            case = cases[sha(source)]
            case["mutation"] = mutation(source.read_text(), broken.read_text())
            case["recovery"] = checked_grade(broken.parent / (arm + "-recovery"), arm, source,
                                             images, HOLDOUT + EXTRA)
            if case["recovery"]["kind"] != "passed":
                raise ValueError(f"Clean recovery failure at {source}")
            try:
                answer = read_json(folder / "answer.json")
            except (FileNotFoundError, ValueError, RecursionError):
                answer = None
            repaired = output / row["filename"]
            row.update(block=index, slot=slot, trial=cell["trial"], writer=cell["writer"],
                       original=str(source.relative_to(HERE)), clean=sha(source),
                       filename=f'{cell["trial"]}/{row["filename"]}', answer=answer,
                       diagnosis=diagnosis(answer if isinstance(answer, dict) else {}, case["mutation"]["line"]),
                       regression=record_test(folder, arm, source, broken, repaired, images))
            if cell["provider"] == "gpt":
                row["xmlCommands"] = xml_commands(folder)
            runs.append(row)
    version, sizes = measure([fixture(root, row) for row in runs] +
                             [destination / row["filename"] for row in runs])
    for row in runs:
        row["before"] = sizes[fixture(root, row)]
        row["after"] = sizes[destination / row["filename"]]
    paths = ("repair_run.py", "repair_report.py", "repair_grade.py", "repair/scoring.py", "repair/task.md",
             "repair/Test.cs.txt", "repair/Recovery.cs.txt", "reader.py", "reader_report.py", "readers/results.json",
             "evidence.py", "evaluate.py", "size.py", "Holdout.cs.txt", "../scorer/Program.cs",
             "../../pilot/grade.py", "../../pilot/collect.py", "../../pilot/author.py", "../Contract.cs")
    metadata = {key: prior[key] for key in ("controller", "node", "modules", "revisions", "replay")}
    dump(destination / "results.json", dict(**metadata, seed=SEED, limit=CALIBRATION.limit, cloc=version,
         inputs={p: sha(HERE / p) for p in paths}, cases=cases, partial=partial, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration", "destination"):
        parser.add_argument(name, type=Path)
    collect(**vars(parser.parse_args()))
