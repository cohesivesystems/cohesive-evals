"""Grade frozen Neon submissions and reconcile paired database traces, usage and LOC."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

import collect
from blind_report import score_answer
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import HOLDOUT
from matched_cases import EXTRA, GROUP, controls, grade
from matched_neon import HERE, POLICY, plan
from repair_report import checked_grade
from size import measure


def available(root, runtime, calibration, assignment):
    """Grade newly frozen files once, refusing to replace any prior verdict."""
    for dispatch in assignment["dispatch"]:
        layout = dispatch["layout"]
        folder = root / str(dispatch["pair"]) / layout
        source = folder / "submission.cs"
        if source.is_file() and not (folder / "grade").exists():
            result = grade(layout, source, folder / "grade", runtime, calibration)
            print(folder.relative_to(root), result["kind"], flush=True)


def final_request(folder, charged):
    """Isolate the last response charge so crossing size is visible on budget stops."""
    last = None
    with (folder / "events.jsonl").open() as events:
        for line in events:
            update = collect.token_update(json.loads(line))
            if update:
                last = update[1]
    if not last:
        raise ValueError("Missing last request")
    delta = last["totalTokens"] - last["cachedInputTokens"]
    if not 0 <= charged - delta < POLICY.limit:
        raise ValueError("Expected to stop at the first budget crossing")
    return dict(beforeLast=charged - delta, lastRequest=last)


def archive(folder, dispatch, case, pair, destination):
    """Keep completed, budget-limited and missing answers distinct from observed repairs."""
    if read_json(folder / "dispatch.json") != dispatch:
        raise ValueError(f"Unexpected dispatch at {folder}")
    session = read_json(folder / "session.json")
    layout = dispatch["layout"]
    code = folder / "submission.cs"
    initial = folder / "initial.cs"
    if sha(initial) != dispatch["initial"] or sha(initial) != pair["input"]["source"]:
        raise ValueError(f"Input mismatch at {folder}")
    record = checked_grade(folder / "grade", layout, code, case["images"], HOLDOUT + EXTRA)
    # Replay the events with the same limit as the live worker. The old study stays immutable.
    usage = collect.counters(folder, session)
    stop = session["stop"]
    if (stop not in ("completed", "token-budget", "wall-budget")
            or (stop == "token-budget") != (usage["charged"] >= POLICY.limit)
            or session["version"] != dispatch["model"]
            or not 0 <= session["thinking"] <= usage["output"]):
        raise ValueError(f"Invalid stop or usage at {folder}")
    output = destination / str(case["pair"])
    output.mkdir(exist_ok=True, parents=True)
    target = output / (layout + ".cs")
    supplied = output / (layout + "-input.cs")
    shutil.copyfile(initial, supplied)
    shutil.copyfile(code, target)
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", supplied, target],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = map(int, diff.stdout.split()[:2]) if diff.returncode else (0, 0)
    row = dict(**dispatch, **record, **usage, **final_request(folder, usage["charged"]),
               stop=stop, version=session["version"],
               seconds=session["elapsedSeconds"], thinking=session["thinking"], budget=session["budget"],
               added=added, removed=removed, filename=str(target.relative_to(destination)),
               supplied=str(supplied.relative_to(destination)),
               groupingCalls=target.read_text().count(GROUP))
    score_answer(folder, row, pair)
    return row


def report(root, runtime, calibration, assignment, destination):
    """Verify every paired input and isolated probe before publishing all twelve outcomes."""
    collect.CALIBRATION = POLICY
    runs = []
    traces = {}
    for dispatch in assignment["dispatch"]:
        case = assignment["cases"][dispatch["pair"] - 1]
        layout = dispatch["layout"]
        folder = root / str(case["pair"]) / layout
        args = root, case, layout, runtime, calibration
        pair = controls(*args)
        pair["singles"] = controls(*args, isolated=True)
        traces[str(folder.relative_to(root))] = pair
        runs.append(archive(folder, dispatch, case, pair, destination))
    version, sizes = measure(destination / r[key] for r in runs for key in ("supplied", "filename"))
    if version != read_json(HERE / "neon/results.json")["cloc"]:
        raise ValueError("Unexpected cloc version")
    for row in runs:
        row["before"] = sizes[destination / row["supplied"]]
        row["after"] = sizes[destination / row["filename"]]
    dump(destination / "results.json", dict(**assignment, cloc=version, controls=traces, runs=runs,
         reporter=sha(Path(__file__))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    paths = args.root, args.runtime, args.calibration
    assignment = read_json(args.root / "plan.json")
    if args.output:
        if plan(*paths) != assignment:
            raise ValueError("Different plan")
        report(*paths, assignment, args.output.resolve())
    else:
        available(*paths, assignment)
