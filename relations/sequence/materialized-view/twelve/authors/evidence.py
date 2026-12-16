"""Reconcile controller usage, original dispatches and isolated grades without publishing transcripts."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from budget import CALIBRATION
from campaign import ARMS, HERE, NODE, TS, node_packet, prepare_net, starter
from collect import MODELS, counters, fingerprint
from cohesive_evals.evidence import dump, read_json, sha
from grade import classify
from participant import SDK, files


def expected(arm, builds):
    """Regenerate the exact starter, prompt and input manifest independently of author edits."""
    if arm in ARMS[3:]:
        source = starter(arm)
        inputs = {name: sha(TS / name) for name in ("tsconfig.json", "package.json", "package-lock.json")}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.ts"
            path.write_text(source)
            inputs[path.name] = sha(path)
        return source, node_packet(arm), inputs, NODE
    with tempfile.TemporaryDirectory() as tmp:
        work, feed, request = prepare_net(Path(tmp), arm, builds)
        return (work / "Search.cs").read_text(), request, {**files(work), **files(feed)}, SDK


def reconcile(folder, provider, arm, baseline, destination, *, extra_checks=()):
    """Verify one frozen turn and return only reproducible counters and outcome evidence."""
    source, request, inputs, image = baseline
    dispatch = read_json(folder / "dispatch.json")
    session = read_json(folder / "session.json")
    grade = read_json(folder / "grade/grade.json")
    suffix = ".cs" if arm in ARMS[:3] else ".ts"
    initial = folder / ("initial" + suffix)
    submission = folder / ("submission" + suffix)
    label = "csharp" if dispatch["arm"] == "Conventional" else dispatch["arm"]
    if (dispatch["stage"] != 7 or dispatch["model"] != MODELS[provider] or label != arm
            or initial.read_text() != source or dispatch["prompt"] != CALIBRATION.prompt(request)
            or dispatch["inputs"] != inputs or dispatch["image"] != image
            or grade["arm"] != arm or grade["source"] != sha(submission)):
        raise ValueError(f"Invalid dispatch or grade at {folder}")
    if session["stop"] not in ("completed", "wall-budget", "token-budget"):
        raise ValueError(f"Incomplete session at {folder}")
    if grade["kind"] in ("passed", "behavior"):
        if classify(grade["verdicts"], 7, extra_checks)["kind"] != grade["kind"]:
            raise ValueError(f"Inconsistent grader result at {folder}")
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", initial, submission],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = map(int, diff.stdout.split()[:2]) if diff.returncode else (0, 0)
    filename = folder.name + suffix
    shutil.copy(submission, destination / filename)
    return dict(arm=arm, provider=provider, model=dispatch["model"], stop=session["stop"],
                seconds=session["elapsedSeconds"], **counters(folder, session), added=added, removed=removed,
                filename=filename, initial=sha(initial), source=sha(submission), inputs=fingerprint(inputs),
                prompt=fingerprint(dispatch["prompt"]), binary=dispatch["binary"], image=image,
                gradeImages=grade["images"], kind=grade["kind"], verdicts=grade.get("verdicts"))


def collect(root, builds, destination):
    """Require both models on each arm and retain the same reference revision and dependency pins."""
    destination.mkdir()
    reference = read_json(builds / "report.json")["conditions"]
    pinned = read_json(HERE.parent / "typescript-sdk.json")["conditions"]
    for key in ("revisions", "groupedSource", "cases"):
        if reference[key] != pinned[key]:
            raise ValueError(f"Different six-arm baseline for {key}")
    for path, value in pinned["inputs"].items():
        if path not in ("compare.py", "typescript_compare.py") and reference["inputs"][path] != value:
            raise ValueError(f"Changed six-arm input {path}")
    results = []
    for arm in ARMS:
        baseline = expected(arm, builds)
        for provider in MODELS:
            folder = root / f"{provider}-{arm}"
            results.append(reconcile(folder, provider, arm, baseline, destination))
    paths = ("authors/campaign.py", "authors/node.md", "authors/stage6.ts", "authors/evaluate.py",
             "authors/evidence.py", "../pilot/author.py", "../pilot/grade.py", "../pilot/collect.py",
             "../pilot/tasks.md", "../pilot/stack.md", "task.md", "typescript-sdk.json")
    dump(destination / "results.json", dict(
        inputs={p: sha(HERE.parent / p) for p in paths}, revisions=reference["revisions"],
        controller="dffeb9c76a8ea5c13e38cba1479716d25069fad9", limit=CALIBRATION.limit,
        node=sha(root / "node-linux"), modules=fingerprint(files(root / "node/node_modules")), runs=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    collect(args.root, args.builds, args.destination)
