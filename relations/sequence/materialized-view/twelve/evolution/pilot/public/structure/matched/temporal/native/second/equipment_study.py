"""Seal stage 20 inputs and use the original paired two-turn controller and evidence exporter."""
import argparse
import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from equipment import HERE, PRIOR, checks, extend, qualify17, starter
from equipment_faults import FAULTS
import time_study as baseline
from time_study import result, study
from repair_study import verdict
from visibility import replace


def packet(base, target, source):
    """Advance the contract, requirement and starter without changing the guide or build."""
    shutil.copytree(base, target)
    extend(target / "work")
    shutil.copyfile(source, target / "work/Search.cs")
    prompt = target / "prompt.md"
    text = replace(prompt.read_text(), "Implement stage 19", "Implement stage 20")
    text = replace(text, "working stage 18 application", "working stage 19 application")
    prompt.write_text(replace(text, "You have 45 minutes", (HERE / "requirement.md").read_text() + "\nYou have 45 minutes"))


def controls(args, slot, source, images):
    """Require positive readback and a specific failure after every inherited check."""
    arm = slot["arm"]
    root = args.output / "controls/grades"
    ref = read_json(root / ("reference-" + arm) / "grade.json")
    neg = read_json(root / f"{arm}-{slot['trial']}-1" / "grade.json")
    positive = verdict(ref)
    negative = verdict(neg)
    if (positive["kind"] != "passed" or ref["images"] != images or neg["images"] != images
            or ref["source"] != sha(HERE / (arm + ".cs")) or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(source) or negative["failed"] != "EV-20-1"
            or not neg["verdicts"]["reason"].startswith("document A expected")):
        raise ValueError(slot["name"])
    return dict(images=images, scorer=ref["scorer"], reference=ref["source"], positive=positive, control=negative)


def manifest(args, prepare=False):
    """Require frozen controller, dependency, reference, scorer and per-pair starter identities."""
    parent = PRIOR / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for arm, feed in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != feed:
            raise ValueError(arm)
    for origin in (parent, baseline.HERE / "manifest.json", baseline.PARENT / "manifest.json",
                   study.HERE / "manifest.json", args.matched / "repair/manifest.json",
                   args.matched / "repair/capacity/manifest.json"):
        for path, digest in read_json(origin)["sealed"].items():
            if sha(origin.parent / path) != digest:
                raise ValueError(path)
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Changed negative controls")
    records = []
    pairs = {}
    for slot, prior in zip(study.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        if any(prior[k] != v for k, v in slot.items()) or study.files(base) != prior["files"]:
            raise ValueError(name)
        source = starter(args.matched, slot)
        target = args.output / "packets" / name
        grades = controls(args, slot, source, prior["images"])
        with TemporaryDirectory() as folder:
            expected = Path(folder) / name
            packet(base, expected, source)
            if prepare:
                shutil.copytree(expected, target)
            hashes = study.files(target)
            if hashes != study.files(expected) or hashes != pairs.setdefault((slot["arm"], slot["trial"]), hashes):
                raise ValueError(name)
        records.append(dict(**slot, starter=sha(source), files=hashes, **grades))
    sealed = ("equipment_study.py", "equipment.py", "equipment_faults.py", "faults.json",
              "Equipment.cs.txt", "Observer.cs.txt", "requirement.md", "protocol.md", "Cohesive.cs",
              "Conventional.cs", "../authoring/results/results.json", "../authoring/replay.json", "../../replay_time.py")
    return dict(records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed},
                **{k: old[k] for k in ("binary", "image", "tokens", "seconds", "model", "sdk", "feeds")})


def validate(args):
    """Refuse live work and export if either copy of the manifest has drifted."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Changed assignment study")


def run(args):
    """Use the baseline dispatch, paired grading and Roslyn scope profiling."""
    with checks():
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
            return
        validate(args)
        if args.action == "live":
            asyncio.run(study.live(args))
        elif args.action == "grade":
            slots = list(study.schedule())
            with patch.object(study, "evaluate", qualify17.evaluate):
                for i in range(0, len(slots), 2):
                    study.grade_pair(args, slots[i:i+2])
        elif args.action == "export":
            import evidence
            args.archive = args.output / "results"
            evidence.export(args, study.schedule, starter, result, validate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
