"""Reconcile the independent pilot and publish only code, counters and grades."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

from author import ARMS, GUIDE, HERE, PACKAGE, ROOT, STUB, application_lock, materialize, packet
from budget import CALIBRATION, Meter, token_update
from cohesive_evals.evidence import dump, read_json, sha
from grade import classify

MODELS = {"gpt": "gpt-6.2-sol", "claude": "claude-sonnet-5-5"}


def fingerprint(value):
    """Hash a canonical manifest or task without serializing any provider transcript."""
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def counters(folder, session):
    """Replay usage and count completed shell and edit events without exposing their content."""
    meter = Meter(CALIBRATION)
    tools = Counter()
    first = None
    shell_bytes = 0
    missing = 0
    guide_seen = None
    header = GUIDE.read_text().splitlines()[0]
    with (folder / "events.jsonl").open() as events:
        for line in events:
            event = json.loads(line)
            usage = token_update(event)
            if usage:
                meter.update(*usage)
                if first is None:
                    first = meter.usage["inputTokens"] - meter.usage["cachedInputTokens"]
            if event["method"] == "item/completed":
                item = event["params"]["item"]
                tools[item["type"]] += 1
                if item["type"] == "commandExecution":
                    # Claude's redacted log already measures the visible UTF-8 response.
                    if item.get("outputBytes") is not None:
                        shell_bytes += item["outputBytes"]
                    elif item.get("aggregatedOutput") is not None:
                        shell_bytes += len(item["aggregatedOutput"].encode())
                        if guide_seen is None and header in item["aggregatedOutput"]:
                            guide_seen = tools["commandExecution"]
                    else:
                        missing += 1
    if meter.usage != session["usage"] or meter.summary() != session["budget"]:
        raise ValueError(f"Usage differs from the session in {folder}")
    inputs = meter.usage["inputTokens"]
    cached = meter.usage["cachedInputTokens"]
    # The Claude controller retains output lengths only, so it cannot establish a read.
    visibility = {"firstGuideOutput": guide_seen} if guide_seen is not None else {}
    return dict(**visibility, openingUncached=first, shellBytes=shell_bytes, missingOutputs=missing,
                uncached=inputs - cached, cached=cached, output=meter.usage["outputTokens"],
                charged=meter.charged, commands=tools["commandExecution"], fileChanges=tools["fileChange"])


def collect(folder, stage, arm, provider, destination, *, followup=False):
    """Reject mismatched prompts, baselines, grades and hashes before archiving a submission."""
    dispatch = read_json(folder / "dispatch.json")
    session = read_json(folder / "session.json")
    original = read_json(folder / "grade/grade.json")
    grade = original if followup else read_json(folder / "final/grade.json")
    for key in ("stage", "arm", "source", "images", "calibration"):
        if original[key] != grade[key]:
            raise ValueError(f"Changed replay input {key} at {folder}")
    initial = folder / "initial.cs"
    source = folder / "submission.cs"
    expected = STUB if stage == 1 else materialize(ROOT / "references" / f"{arm}.cs", stage - 1)
    if (dispatch["model"] != MODELS[provider] or dispatch["prompt"] != CALIBRATION.prompt(packet(arm, stage))
            or initial.read_text() != expected or sha(initial) != dispatch["inputs"]["Search.cs"]
            or grade["source"] != sha(source) or grade["calibration"]):
        raise ValueError(f"Invalid provenance at {folder}")
    for record in (dispatch, grade):
        if (record["stage"], record["arm"]) != (stage, arm):
            raise ValueError(f"Wrong checkpoint at {folder}")
    if grade["kind"] in ("behavior", "passed") and classify(grade["verdicts"], stage)["kind"] != grade["kind"]:
        raise ValueError(f"Inconsistent verdicts at {folder}")
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", initial, source],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = (map(int, diff.stdout.split()[:2]) if diff.returncode else (0, 0))
    if added or removed:
        shutil.copyfile(source, destination / f"{folder.name}.cs")
    return dict(stage=stage, arm=arm, provider=provider, stop=session["stop"], seconds=session["elapsedSeconds"],
                **counters(folder, session), added=added, removed=removed, initial=sha(initial), source=sha(source),
                inputs=fingerprint(dispatch["inputs"]), prompt=fingerprint(dispatch["prompt"]),
                originalKind=original["kind"], kind=grade["kind"], verdicts=grade.get("verdicts"))


def lock_hash(package_only):
    """Hash the exact UTF-8 lockfile staged by the offline author."""
    lock = application_lock("Cohesive", package_only)
    return sha256((json.dumps(lock, indent=2, ensure_ascii=False) + "\n").encode()).hexdigest()


def verify_followup(dispatch, baseline, package_only=False):
    """Reject any change to a baseline dispatch except the selected guide delivery."""
    arm = dispatch["arm"]
    stage = dispatch["stage"]
    previous = next(r for r in baseline["runs"] if r["arm"] == arm and r["stage"] == stage)
    inputs = dispatch["inputs"].copy()
    if arm == "Cohesive" and package_only:
        if inputs[PACKAGE.name] != sha(PACKAGE) or inputs["packages.lock.json"] != lock_hash(True):
            raise ValueError("Unexpected documentation package or lock")
        inputs[PACKAGE.name] = sha(ROOT / "sdk" / PACKAGE.name)
        inputs["packages.lock.json"] = lock_hash(False)
    elif arm == "Cohesive" and inputs.pop(GUIDE.name, None) != sha(GUIDE):
        raise ValueError("Missing or altered quickstart")
    if fingerprint(inputs) != previous["inputs"] or fingerprint(dispatch["prompt"]) != previous["prompt"]:
        raise ValueError("Prompt or baseline workspace changed")


def campaign(root, destination, *, quickstart=False, package_only=False, twelve=False):
    """Require the complete original or follow-up matrix and matched provider inputs."""
    followup = quickstart or package_only
    baseline = read_json(HERE / "results/results.json") if followup else None
    destination.mkdir()
    runs = []
    images = None
    binary = None
    stages = (7,) if twelve else range(1, 3 if followup else 7)
    for stage in stages:
        for arm in ARMS:
            for provider in MODELS:
                folder = root / f"{stage}-{provider}-{arm}"
                runs.append(collect(folder, stage, arm, provider, destination, followup=followup or twelve))
                dispatch = read_json(folder / "dispatch.json")
                current = read_json(folder / "grade/grade.json")["images"]
                if twelve:
                    inputs = dispatch["inputs"]
                    if inputs["Contract.cs"] != sha(ROOT / "twelve/Contract.cs"):
                        raise ValueError("Wrong twelve-input contract")
                    if arm == "Cohesive" and (inputs[PACKAGE.name] != sha(PACKAGE)
                                              or inputs["packages.lock.json"] != lock_hash(True)):
                        raise ValueError("Wrong twelve-input SDK package or lock")
                if followup:
                    verify_followup(dispatch, baseline, package_only)
                    if current != baseline["images"] or baseline["models"] != MODELS:
                        raise ValueError("Pilot images or models changed")
                    if provider == "gpt" and dispatch["binary"] != baseline["execServer"]:
                        raise ValueError("Exec server changed")
                if images is None:
                    images = current
                    binary = dispatch["binary"]
                if (current != images or dispatch["image"] not in images
                        or dispatch["binary"] != (binary if provider == "gpt" else None)):
                    raise ValueError(f"Runtime changed at {folder}")
            for field in ("inputs", "prompt", "initial"):
                if runs[-1][field] != runs[-2][field]:
                    raise ValueError(f"Unmatched {field} at {stage} {arm}")
    report = dict(models=MODELS, images=images, execServer=binary, runs=runs)
    if followup:
        report.update(guide=sha(GUIDE), baseline=sha(HERE / "results/results.json"))
    if package_only or twelve:
        report["package"] = sha(PACKAGE)
    dump(destination / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--quickstart", action="store_true")
    mode.add_argument("--package-only", action="store_true")
    mode.add_argument("--twelve", action="store_true")
    args = parser.parse_args()
    campaign(args.root, args.destination, quickstart=args.quickstart, package_only=args.package_only, twelve=args.twelve)
