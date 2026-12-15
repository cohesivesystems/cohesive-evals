"""Grade a repeated six-arm campaign against the original schedule and the independent holdout."""
import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from campaign import ARMS, HERE, TS
from collect import MODELS
from evaluate import evaluate, HOLDOUT
from typescript_compare import group_dependencies


def reference(arm, folder):
    """Assemble one qualified reference in the same single-file interface as submitted code."""
    if arm in ARMS[:3]:
        references = folder / "references"
        references.mkdir()
        source = references / ("Conventional.cs" if arm == "csharp" else "Cohesive.cs")
        source.write_bytes((TS.parent / "references" / source.name).read_bytes())
        if arm == "candidate":
            group_dependencies(folder)
        return source
    modules = ["store", "conventional" if arm == "conventional" else "effect"]
    if arm == "alchemy":
        modules.append("alchemy")
    source = folder / "store.ts"
    source.write_text("\n".join(line for name in modules for line in (TS / f"{name}.ts").read_text().splitlines()
                                if 'from "./store.js"' not in line and 'from "./effect.js"' not in line) + "\n")
    return source


def prepare_replay(root, runtime, output, relations):
    """Capture unpatched reference outcomes and isolate the Relations change for replay."""
    output.mkdir()
    for arm in ("parent", "candidate"):
        feed = root / "1" / ("claude-" + arm) / "feed"
        with TemporaryDirectory() as tmp:
            source = reference(arm, Path(tmp))
            record = evaluate(arm, source, output / arm, runtime, feed, holdout=True)
            print(arm, "original", record["kind"], flush=True)
        library = output / ("new-" + arm) / "lib"
        shutil.copytree(feed / "lib", library)
        shutil.copyfile(relations, library / "Cohesive.Relations.dll")


def calibrate(output, runtime):
    """Gate the holdout on six complete references and three independent omission controls."""
    output.mkdir(exist_ok=True)
    for arm in ARMS:
        modes = ["reference"]
        if arm == "csharp":
            modes.extend(["skip-wide", "skip-delete", "skip-retry"])
        for index, mode in enumerate(modes):
            with TemporaryDirectory() as tmp:
                source = reference(arm, Path(tmp))
                grade = evaluate(arm, source, output / f"{arm}-{mode}", runtime, output / ("new-" + arm),
                                 holdout=True, mode=mode)
                expected = HOLDOUT[index - 1] if index else None
                if grade["kind"] != ("behavior" if index else "passed") or grade["verdicts"]["failed"] != expected:
                    raise ValueError(f"Unexpected calibration for {arm} {mode}: {grade}")
                print(arm, mode, flush=True)


def grade_trials(root, runtime, calibration, holdout):
    """Grade each frozen submission in its own sandbox, keeping the original runtime and replay separate."""
    for trial in range(1, 4):
        for arm in ARMS:
            for provider in MODELS:
                folder = root / str(trial) / f"{provider}-{arm}"
                source = folder / ("submission.cs" if arm in ARMS[:3] else "submission.ts")
                output = folder / ("holdout" if holdout else "grade")
                if not source.exists() or (output / "grade.json").exists():
                    continue
                if holdout and arm in ("parent", "candidate"):
                    feed = calibration / ("new-" + arm)
                else:
                    feed = folder / "feed"
                record = evaluate(arm, source, output, runtime, feed, holdout=holdout)
                print(trial, arm, provider, record["kind"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("grade", "calibrate", "holdout"))
    parser.add_argument("root", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("calibration", type=Path)
    parser.add_argument("--relations", type=Path)
    args = parser.parse_args()
    if args.action == "calibrate":
        if args.relations:
            prepare_replay(args.root, args.runtime, args.calibration, args.relations)
        calibrate(args.calibration, args.runtime)
    else:
        grade_trials(args.root, args.runtime, args.calibration, args.action == "holdout")
