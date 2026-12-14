"""Qualify a pinned build, grade randomized authors and reconcile their code and usage."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from budget import CALIBRATION
from campaign import HERE
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import run
from collect import fingerprint
from evaluate import HOLDOUT, evaluate
from evidence import reconcile
from grade import classify
from participant import SDK, files
from randomized import REVISION, SEED, schedule, workspace
from size import annotate, historical, measure
from typescript_compare import compile_sdk, stage


def build(root, sdk):
    """Extract one immutable revision and qualify the default binding before dispatch."""
    checkout = root / "sdk"
    checkout.mkdir(parents=True)
    archive = root / "sources.tar"
    run("git", "archive", "-o", archive, REVISION, "Directory.Build.props", "src",
        "eng/examples/rooted-page", cwd=sdk)
    run("tar", "-xf", archive, "-C", checkout)
    builds = root / "build"
    builds.mkdir()
    stage(builds / "template", False, False, sdk_template=True)
    adapter = checkout / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
    compile_sdk(builds / "parentmeasure", builds / "template", adapter)
    _, feed, _ = workspace(root / "check", root, "on")
    grade = evaluate("parent", HERE.parent / "references/Cohesive.cs", root / "reference", root, feed,
                     holdout=True)
    if grade["kind"] != "passed":
        raise RuntimeError(grade)


def grade_available(root):
    """Run each frozen author on both schedules once, with the same verified feed."""
    feed = root / "check/feed"
    for index, block in enumerate(schedule(), 1):
        for cell in block:
            folder = root / str(index) / cell
            source = folder / "submission.cs"
            if not source.exists():
                continue
            if files(folder / "feed") != files(feed):
                raise ValueError(f"Different feed for {folder}")
            for mode in ("grade", "holdout"):
                output = folder / mode
                if (output / "grade.json").exists():
                    continue
                result = evaluate("parent", source, output, root, feed, holdout=mode == "holdout")
                print(index, cell, mode, result["kind"], flush=True)


def baselines(root):
    """Reject any difference beyond the guide directory and its prompt note."""
    starts = {}
    for condition in ("off", "on"):
        with TemporaryDirectory() as tmp:
            work, feed, request = workspace(Path(tmp), root, condition)
            if files(feed) != files(root / "check/feed"):
                raise ValueError("Calibration and dispatch SDKs differ")
            starts[condition] = (work / "Search.cs").read_text(), request, {**files(work), **files(feed)}, SDK
    off, on = starts["off"], starts["on"]
    if off[0] != on[0] or not on[1].startswith(off[1] + "\nSee guide/Program.cs"):
        raise ValueError("Starter or task mismatch")
    if {key: value for key, value in on[2].items() if not key.startswith("guide/")} != off[2]:
        raise ValueError("Unexpected workspace difference")
    return starts


def collect(root, destination):
    """Require all randomized slots, matching input hashes, token events and independent grades."""
    if read_json(root / "schedule.json") != schedule():
        raise ValueError("Assignment differs from the recorded seed")
    reference = read_json(root / "reference/grade.json")
    if (reference["source"] != sha(HERE.parent / "references/Cohesive.cs")
            or classify(reference["verdicts"], 7, HOLDOUT)["kind"] != "passed"):
        raise ValueError("Reference failed qualification")
    starts = baselines(root)
    runs = []
    for index, block in enumerate(schedule(), 1):
        output = destination / str(index)
        output.mkdir(parents=True, exist_ok=True)
        for slot, cell in enumerate(block, 1):
            provider, condition = cell.split("-")
            folder = root / str(index) / cell
            row = reconcile(folder, provider, "parent", starts[condition], output)
            held = read_json(folder / "holdout/grade.json")
            if (held["arm"] != row["arm"] or held["source"] != row["source"]
                    or held["images"] != row["gradeImages"] or held["images"] != reference["images"]):
                raise ValueError(f"Different replay inputs at {folder}")
            if held["kind"] in ("behavior", "passed"):
                if classify(held["verdicts"], 7, HOLDOUT)["kind"] != held["kind"]:
                    raise ValueError(f"Invalid replay grade at {folder}")
            row.update(trial=index, slot=slot, guide=condition, holdout=held,
                       filename=f'{index}/{row["filename"]}')
            runs.append(row)
    sizes = annotate(destination, runs, {"parent": root / "check/initial.cs"})
    example = root / "sdk/eng/examples/rooted-page/Program.cs"
    _, guide_sizes = measure([example])
    previous = read_json(HERE / "repeated/results.json")
    paths = [*previous["inputs"], "authors/randomized.py", "authors/guide_results.py", "authors/size.py",
             "references/Cohesive.cs", "Contract.cs", "compare.py", "typescript_compare.py"]
    guide = {k: v for k, v in starts["on"][2].items() if k.startswith("guide/")}
    dump(destination / "results.json", dict(
        revision=REVISION, layout=3, seed=SEED, schedule=schedule(), limit=CALIBRATION.limit,
        controller=previous["controller"], reference=reference, guide=guide, guideSize=guide_sizes[example],
        feed=fingerprint(files(root / "check/feed")), inputs={p: sha(HERE.parent / p) for p in paths},
        **sizes, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "grade", "collect", "history"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.action == "build":
        if not args.sdk:
            parser.error("build requires --sdk")
        build(root, args.sdk)
    elif args.action == "grade":
        grade_available(root)
    elif args.action == "history":
        dump(root.with_name(root.name + "-loc.json"), historical(root))
    else:
        collect(root, args.output or root / "results")
