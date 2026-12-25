"""Reconcile sealed author receipts, controller counters and isolated evolution verdicts."""
import argparse
from pathlib import Path
import shutil
import subprocess

from turn import MANIFEST, verify
from freeze import HERE, SDK
from collect import counters
from evolution.qualify import checks
from authors.size import measure
from cohesive_evals.evidence import dump, read_json, sha


def reconcile(entry, base, manifest, qualification, previous):
    """Validate the precise turn input including cumulative ancestry and the sealed output."""
    name, arm, stage = entry["name"], entry["arm"], entry["stage"]
    folder = base / "live" / name
    dispatch = read_json(folder / "dispatch.json")
    session = read_json(folder / "session.json")
    receipt = read_json(folder / "receipt.json")
    grade = read_json(base / "grades" / name / "grade.json")
    packet = manifest["packets"][arm + str(stage)]
    files = {key[5:]: value for key, value in packet.items() if key.startswith("work/")}
    if entry["previous"]:
        files["Search.cs"] = previous[entry["previous"]]["source"]
    initial, source = folder / "initial.cs", folder / "submission.cs"
    provider = entry["provider"]
    binary = manifest["execServer"] if provider == "gpt" else None
    expected = dict(stage=stage, arm=arm, model=manifest["models"][provider],
                    prompt=(base / "locked" / (arm + str(stage)) / "prompt.md").read_text(),
                    image=SDK, inputs={**files, **manifest["feeds"][arm]}, binary=binary)
    if dispatch != expected or receipt != dict(name=name, initial=sha(initial), source=sha(source)):
        raise ValueError(f"Dispatch or receipt mismatch for {name}")
    if receipt["initial"] != files["Search.cs"] or session["stop"] not in ("completed", "token-budget", "wall-budget"):
        raise ValueError(f"Invalid starting point or stop for {name}")
    qualified = qualification["cases"][arm.lower() + str(stage)]
    calibration = read_json(base / "calibration" / (arm + str(stage)) / "grade.json")
    if (grade["name"] != name or grade["calibration"] or grade["source"] != receipt["source"]
            or grade["scorer"] != qualified["scorer"] or grade["images"] != calibration["images"]
            or not calibration["calibration"] or calibration["source"] != qualified["source"]
            or calibration["kind"] != "passed" or not calibration["reopened"]
            or calibration["verdicts"]["passed"] != checks(stage)):
        raise ValueError(f"Unmatched grade or calibration for {name}")
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", initial, source],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = map(int, diff.stdout.split()[:2]) if diff.returncode else (0, 0)
    outcome = result(grade, stage, name)
    # Keep the original result. Apply the second observer only to residual unsupported shapes.
    if stage >= 10:
        for directory in ("replay", "arrays"):
            replay = read_json(base / directory / name / "grade.json")
            for field in ("name", "source", "scorer", "calibration", "images"):
                if replay[field] != grade[field]:
                    raise ValueError(f"Unpaired diagnostic for {name}")
            outcome[directory] = result(replay, stage, name)
            outcome[directory]["probe"] = replay["diagnosticProbe"]
            if replay["kind"] != "unsupported":
                break
    return dict(**receipt, stop=session["stop"], seconds=session["elapsedSeconds"],
                **counters(folder, session), added=added, removed=removed, **outcome)


def result(grade, stage, name):
    """Validate the exact observed prefix and separate unexecuted checks from failures."""
    verdict = grade.get("verdicts")
    if grade["kind"] in ("behavior", "passed", "readback"):
        schedule = checks(stage)
        end = schedule.index(verdict["failed"]) if verdict["failed"] else len(schedule)
        if verdict["passed"] != schedule[:end] or (grade["kind"] == "behavior") != bool(verdict["failed"]):
            raise ValueError(f"Invalid verdict order for {name}")
        if grade["kind"] == "passed" and not grade.get("reopened"):
            raise ValueError(f"Missing readback for {name}")
    if grade["kind"] not in ("passed", "behavior", "readback", "runtime", "build", "unsupported"):
        raise ValueError(f"Unresolved infrastructure issue for {name}")
    return dict(kind=grade["kind"], passed=len(verdict["passed"]) if verdict else None,
                failed=verdict["failed"] if verdict else None, reopened=grade.get("reopened"))


def report(base, destination):
    """Collect all planned attempts once, omitting raw prompts, transcripts and service logs."""
    manifest = verify(base / "locked")
    qualification = read_json(HERE / "qualified.json")["conditions"]
    rows = {}
    paths = []
    for entry in manifest["schedule"]:
        name = entry["name"]
        rows[name] = reconcile(entry, base, manifest, qualification, rows)
        paths.extend(base / "live" / name / f"{stem}.cs" for stem in ("initial", "submission"))
    version, counts = measure(paths)
    destination.mkdir()
    for path in paths:
        row = rows[path.parent.name]
        row[path.stem + "LOC"] = counts[path]["code"]
        if path.stem == "submission":
            shutil.copyfile(path, destination / (path.parent.name + ".cs"))
    scripts = ["evaluate.py", "diagnostic.py", "report.py", "turn.py", "freeze.py", "../../../pilot/grade.py"]
    directory = MANIFEST.parent
    dump(destination / "results.json", dict(
        manifest=sha(MANIFEST), cloc=version, qualification=sha(HERE / "qualified.json"),
        scripts={path: sha(directory / path) for path in scripts},
        images=read_json(base / "calibration/Conventional8/grade.json")["images"],
        runs=list(rows.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    report(args.base, args.destination)
