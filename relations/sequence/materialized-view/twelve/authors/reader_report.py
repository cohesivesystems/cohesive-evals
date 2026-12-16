"""Reconcile paired reader evidence without publishing workspaces or model transcripts."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from budget import CALIBRATION
from campaign import ARMS, HERE
from collect import fingerprint
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import HOLDOUT
from evidence import reconcile
from grade import classify
from participant import files
from reader import READERS, SEED, assignment, folder_for, original, prepare
from readers.scoring import score
from size import measure


def answers(folder, cell, source):
    """Keep absent or malformed predictions separate from executable grading."""
    path = folder / "answer.json"
    if not path.is_file():
        return dict(status="missing")
    try:
        answer = json.loads(path.read_bytes())
    except (ValueError, RecursionError):
        return dict(status="malformed", digest=sha(path))
    if not isinstance(answer, dict):
        return dict(status="malformed", digest=sha(path))
    return dict(status="submitted", answer=answer, scores=score(cell["arm"], source, answer))


def xml_commands(folder):
    """Count explicit XML mentions in GPT shell commands as a post hoc exploration measure."""
    count = 0
    with (folder / "events.jsonl").open() as stream:
        for line in stream:
            event = json.loads(line)
            if event.get("method") != "item/completed":
                continue
            item = event["params"]["item"]
            if item["type"] == "commandExecution" and ".xml" in item["command"].lower():
                count += 1
    return count


def references(root):
    """Verify all omission controls and qualified changes using ordered verdicts."""
    records = {}
    for arm in ARMS:
        modes = ["unchanged", "correct"]
        if arm == "csharp":
            modes.append("unchecked")
        for mode in modes:
            key = arm + "-" + mode
            record = read_json(root / key / "grade.json")
            expected = None if mode == "correct" else "collections"
            if (record["arm"] != arm or record["verdicts"]["failed"] != expected
                    or classify(record["verdicts"], 7, HOLDOUT)["kind"] != record["kind"]):
                raise ValueError(f"Bad calibration for {key}")
            records[key] = record
    return records


def collect(root, runtime, calibration, destination):
    """Rebuild the author-to-reader mapping and check manifests, usage, code, grades and sizes."""
    previous = read_json(HERE / "repeated/results.json")
    if read_json(root / "assignment.json") != assignment():
        raise ValueError("Assignment changed")
    if (sha(runtime / "node-linux") != previous["node"]
            or fingerprint(files(runtime / "node/node_modules")) != previous["modules"]):
        raise ValueError("Unexpected Node runtime")
    libraries = {}
    for arm in ("parent", "candidate"):
        libraries[arm] = files(calibration / ("new-" + arm) / "lib")
        if libraries[arm]["Cohesive.Relations.dll"] != previous["replay"]["relations"][arm]["after"]:
            raise ValueError(f"Unexpected Relations assembly in {arm}")
    checks = references(root)
    runs = []
    replays = {}
    for index, block in enumerate(assignment(), 1):
        for slot, cell in enumerate(block, 1):
            folder = folder_for(root, cell)
            source = original(cell)
            replay = root / str(cell["trial"]) / ("original-" + cell["arm"]) / "grade.json"
            witness = read_json(replay)
            if (witness["source"] != sha(source) or witness["arm"] != cell["arm"]
                    or classify(witness["verdicts"], 7, ("prediction",))["kind"] != "passed"):
                raise ValueError(f"Unverified reader scenario at {source}")
            replays[witness["source"]] = witness
            with TemporaryDirectory() as tmp:
                _, request, image, _, inputs, _ = prepare(Path(tmp), cell, runtime, calibration)
            baseline = (source.read_text(), request, inputs, image)
            output = destination / str(cell["trial"])
            output.mkdir(parents=True, exist_ok=True)
            row = reconcile(folder, cell["provider"], cell["arm"], baseline, output, extra_checks=HOLDOUT)
            if row["gradeImages"] != checks[cell["arm"] + "-correct"]["images"]:
                raise ValueError(f"Grading environment changed at {folder}")
            row.update(block=index, slot=slot, trial=cell["trial"], writer=cell["writer"],
                       original=str(source.relative_to(HERE)), filename=f'{cell["trial"]}/{row["filename"]}',
                       reading=answers(folder, cell, source.read_text()))
            # Claude retains output lengths but redacts command text.
            if cell["provider"] == "gpt":
                row["xmlCommands"] = xml_commands(folder)
            runs.append(row)
    version, sizes = measure([HERE / row["original"] for row in runs] +
                             [destination / row["filename"] for row in runs])
    for row in runs:
        row["before"] = sizes[HERE / row["original"]]
        row["after"] = sizes[destination / row["filename"]]
    paths = ("authors/reader.py", "authors/reader_grade.py", "authors/reader_report.py",
             "authors/readers/task.md", "authors/readers/Scenario.cs.txt", "authors/readers/scoring.py", "authors/repeated/results.json",
             "authors/repeat.py", "authors/evidence.py", "authors/evaluate.py", "authors/size.py",
             "authors/Holdout.cs.txt", "authors/campaign.py", "Contract.cs", "scorer/Program.cs",
             "../pilot/grade.py", "../pilot/author.py", "../pilot/collect.py")
    metadata = {key: previous[key] for key in ("controller", "node", "modules", "revisions", "replay")}
    dump(destination / "results.json", dict(**metadata, seed=SEED, limit=CALIBRATION.limit, cloc=version,
        inputs={p: sha(HERE.parent / p) for p in paths}, libraries=libraries, calibration=checks, originals=replays, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration", "destination"):
        parser.add_argument(name, type=Path)
    collect(**vars(parser.parse_args()))
