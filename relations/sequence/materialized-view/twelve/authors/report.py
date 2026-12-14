"""Reconcile the repeated campaign and its separate holdout without exporting controller logs."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from campaign import ARMS, HERE
from collect import MODELS, fingerprint
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import HOLDOUT
from evidence import expected, reconcile
from grade import classify
from guided import prepare
from participant import SDK, files


def baseline(arm, builds, guide):
    """Regenerate guided manifests for SDK trials and unchanged manifests for controls."""
    if arm not in ("parent", "candidate"):
        return expected(arm, builds)
    with TemporaryDirectory() as tmp:
        work, feed, request = prepare(Path(tmp), arm, builds, guide)
        return (work / "Search.cs").read_text(), request, {**files(work), **files(feed)}, SDK


def calibration_records(folder, runtime):
    """Keep original reference crashes separate and verify the single assembly substitution."""
    records = {}
    replacement = {}
    for arm in ARMS:
        modes = [arm + "-reference"]
        if arm == "csharp":
            modes.extend("csharp-skip-" + label for label in ("wide", "delete", "retry"))
        if arm in ("parent", "candidate"):
            original = files(runtime / ("claude-" + arm) / "feed/lib")
            patched = files(folder / ("new-" + arm) / "lib")
            dll = "Cohesive.Relations.dll"
            if original.keys() != patched.keys() or {k for k in original if original[k] != patched[k]} != {dll}:
                raise ValueError(f"Unexpected library changes for {arm}")
            replacement[arm] = dict(before=original[dll], after=patched[dll])
            modes.append(arm)
        for name in modes:
            record = read_json(folder / name / "grade.json")
            if name == arm:
                record["diagnostic"] = (folder / name / "runtime.log").read_text().strip()
            records[name] = record
    return records, replacement


def report(root, builds, guide, runtime, calibration, destination):
    """Check all paired trials against the pilot before publishing source and counters."""
    pilot = read_json(HERE / "results/results.json")
    if (read_json(builds / "report.json")["conditions"]["revisions"] != pilot["revisions"]
            or sha(runtime / "node-linux") != pilot["node"]
            or fingerprint(files(runtime / "node/node_modules")) != pilot["modules"]):
        raise ValueError("Runtime differs from the original pilot")
    records, replacement = calibration_records(calibration, root / "1")
    runs = []
    for arm in ARMS:
        start = baseline(arm, builds, guide)
        for trial in range(1, 4):
            directory = destination / str(trial)
            directory.mkdir(parents=True, exist_ok=True)
            for provider in MODELS:
                folder = root / str(trial) / f"{provider}-{arm}"
                row = reconcile(folder, provider, arm, start, directory)
                held = read_json(folder / "holdout/grade.json")
                if held["source"] != row["source"] or held["arm"] != arm or held["images"] != row["gradeImages"]:
                    raise ValueError(f"Unpaired holdout at {folder}")
                if held["kind"] in ("behavior", "passed"):
                    if classify(held["verdicts"], 7, HOLDOUT)["kind"] != held["kind"]:
                        raise ValueError(f"Inconsistent verdict at {folder}")
                row.update(trial=trial, filename=f'{trial}/{row["filename"]}', holdout=held)
                runs.append(row)
    paths = [*pilot["inputs"], "authors/guided.py", "authors/repeat.py", "authors/report.py",
             "authors/Holdout.cs.txt", "scorer/Program.cs", "authors/results/results.json"]
    metadata = {key: pilot[key] for key in ("revisions", "controller", "limit", "node", "modules")}
    dump(destination / "results.json", dict(
        **metadata, inputs={p: sha(HERE.parent / p) for p in paths},
        guide=dict(revision="0c54052fd3fe9901f5a73c81d8754239a07b8edf", source=sha(guide / "Program.cs")),
        replay=dict(revision="faa7818cd315d3be2970193c2263c90bfd04489b", relations=replacement),
        calibration=records, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for parameter in ("root", "builds", "guide", "runtime", "calibration", "destination"):
        parser.add_argument(parameter, type=Path)
    report(**vars(parser.parse_args()))
