"""Qualify the Process marker diagnostic and warehouse startup independently of #357 first grades."""
import argparse
import gzip
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json
from grade_release import compiled_host
from registration_results import other_warehouse
from registration_trial import DATA as ORIGINAL, IMAGE, ORDER, VALIDATION, VARIABLE, export, sandbox
from replay_sdk import copy_starter
from sdk_release import checked, relock
from stage_sdk import change_sdk
from trial import apply, tool_digest
from verify_pause import CHECKPOINT, CLEAN, grade, panel

DATA = ORIGINAL / "partition"
SDK = read_json(DATA / "sdk.json")
RESULTS = "6d77a58714934130e752bb832bf469d663b5c9d2b652505971a4c3e7b8694e8f"
RUNNABLE = ("1-source", "1-cli", "2-source")


def stage(starter, feed, root):
    """Verify original public patches against the sealed starter before changing any package."""
    pins = read_json(ORIGINAL / "pins.json")
    if tool_digest(starter) != pins["starter"]:
        raise ValueError("Wrong #357 starter")
    rows = read_json(checked(ORIGINAL / "results.json", RESULTS))
    for row in rows:
        slot = row["slot"]
        patch = ORIGINAL / "submissions" / (slot + ".patch")
        with TemporaryDirectory() as scratch:
            original = Path(scratch) / "source"
            shutil.copytree(starter, original)
            snapshot = patch.with_suffix(".export.patch.gz")
            if snapshot.exists():
                delta = Path(scratch) / "export.patch"
                delta.write_bytes(gzip.decompress(snapshot.read_bytes()))
                apply(original, delta)
            apply(original, patch)
            if tool_digest(original) != row["tree"]:
                raise ValueError(f"Frozen submission drift in {slot}")
    upgraded = root / "raw/starter"
    copy_starter(starter, upgraded)
    change_sdk(upgraded, feed, SDK)
    project = upgraded / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(SDK["previous"], SDK["revision"][:8]))
    relock(upgraded, "Development")
    shutil.copyfile(feed / "dependency-manifest.json", upgraded / "dependency-manifest.json")
    for slot in ORDER:
        target = root / "raw" / slot
        shutil.copytree(upgraded, target)
        apply(target, ORIGINAL / "submissions" / (slot + ".patch"))


def diagnose(work):
    """Separate a reachable marker from unrelated build failures, including compiler cascades."""
    with compiled_host(work, image=IMAGE) as (_, build):
        output = build.stdout + build.stderr
        if not build.returncode:
            return {"build": "passed", "markers": []}
        errors = sorted(set(re.findall(r"([^/\s]+\.cs)\((\d+),\d+\): error (\w+): ([^\n]+)", output)))
        markers = [dict(file=file, line=int(line)) for file, line, code, detail in errors
                   if code == "COHPC003" and "path can reach process.Unreachable" in detail]
        if not markers:
            raise RuntimeError(output[-1200:])
        return {"build": "rejected", "markers": markers, "codes": sorted({e[2] for e in errors})}


def inspect(root):
    """Compile the shared starter first so its own defect stays distinct from author edits."""
    for name in ("starter", *ORDER):
        work = root / "raw" / name
        result = diagnose(work)
        dump(root / (name + ".json"), result)
        print(name, result, flush=True)


def repair(root, slot, *, initialize=True):
    """Apply the shared cleanup and the minimum slot-specific change on a new copy."""
    work = root / ("fixed" if initialize else "required-only") / slot
    shutil.copytree(root / "raw" / slot, work)
    apply(work, DATA / "starter.patch")
    if slot == "1-cli":
        apply(work, DATA / "required.patch")
    if initialize and slot in RUNNABLE:
        apply(work, DATA / (slot + ".patch"))
    return work


def validate(work):
    """Require successful compilation and all configured development checks in an empty fixture."""
    with compiled_host(work, image=IMAGE, environment={VARIABLE: VALIDATION}) as (host, build):
        if build.returncode:
            raise RuntimeError((build.stdout + build.stderr)[-1500:])
        with sandbox(host):
            report = export(host, 0)
            if any(item["status"] != "passed" for item in report):
                raise RuntimeError(report)
            return dict(tree=tool_digest(work), checks=[item["name"] for item in report])


def exercise(root, archive, previous, slot):
    """Run the untouched panel and a separate second-site check against one post-session tree."""
    checked(archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(previous) != CLEAN:
        raise ValueError("Pre-upgrade application drift")
    work = root / "fixed" / slot
    record = read_json(root / "validation" / (slot + ".json"))
    if tool_digest(work) != record["tree"]:
        raise ValueError(f"Preflight tree changed for {slot}")
    output = root / "grades" / slot
    if output.exists():
        raise FileExistsError(output)
    extra = other_warehouse(work, archive, previous, root / "other" / slot)
    print(slot, "second warehouse", extra["kind"], flush=True)
    grade(work, archive, previous, output, None)


def control(root, archive, previous):
    """Hold the CLI guard repair fixed and omit only partition startup on a separate copy."""
    checked(archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(previous) != CLEAN:
        raise ValueError("Pre-upgrade application drift")
    work = repair(root, "1-cli", initialize=False)
    record = validate(work)
    record["other"] = other_warehouse(work, archive, previous, root / "negative")
    dump(root / "negative.json", record)


def report(root, previous):
    """Collect all original schedules and the separate follow-up. Never infer missing passes."""
    if tool_digest(previous) != CLEAN:
        raise ValueError("Pre-upgrade application drift")
    records = {}
    for name in ("starter", *ORDER):
        slot = dict(raw=read_json(root / (name + ".json")))
        records[name] = slot
        if name == "2-cli":
            # This incomplete submission lacks a storage registration and its success map conflicts.
            continue
        prepared = read_json(root / "validation" / (name + ".json"))
        if tool_digest(root / "fixed" / name) != prepared["tree"]:
            raise ValueError(f"Changed replay application for {name}")
        slot["preflight"] = prepared
        if name in RUNNABLE:
            slot["other"] = read_json(root / "other" / name / "control.scope.json")
            slot["panel"] = {}
            for case in panel(previous):
                record = read_json(root / "grades" / name / (case + ".json"))
                slot["panel"][case] = {key: record[key] for key in
                                      ("kind", "assertion", "status", "overlap", "barrier") if key in record}
    return dict(firstGrades=RESULTS, sdk=SDK["revision"], cases=records, requiredOnly=read_json(root / "negative.json"))


def main():
    """Rebuild from a verified starter in a fresh directory. Publish a report only after all stages."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("starter", "feed", "root", "archive", "previous"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    root = args.root
    stage(args.starter, args.feed, root)
    inspect(root)
    (root / "validation").mkdir()
    for slot in ("starter", *RUNNABLE):
        work = repair(root, slot)
        dump(root / "validation" / (slot + ".json"), validate(work))
    for slot in RUNNABLE:
        exercise(root, args.archive, args.previous, slot)
    control(root, args.archive, args.previous)
    dump(root / "report.json", report(root, args.previous))


if __name__ == "__main__":
    main()
