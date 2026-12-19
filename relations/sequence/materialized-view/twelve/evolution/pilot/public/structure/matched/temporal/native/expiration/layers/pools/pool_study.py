"""Seal stage 23 inputs, retaining the earlier controller, scoring and effort accounting."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import expiry_study as original
from expiry_study import study
from pools import BASE, HERE, checks, extend, repair_study, replace, starter
from qualify_pools import FAULTS


def packet(base, target, source):
    """Advance one implementation without exposing questions, solutions or the hidden fixture."""
    shutil.copytree(base, target)
    work = target / "work"
    extend(work)
    shutil.copyfile(source, work / "Search.cs")
    guide = work / "SDK.md"
    if guide.exists():
        guide.write_text(guide.read_text() + "\n" + (HERE / "computed.md").read_text())
    prompt = target / "prompt.md"
    text = replace(prompt.read_text(), "Implement stage 22", "Implement stage 23")
    text = replace(text, "working stage 21 application", "working stage 22 application")
    prompt.write_text(replace(text, "You have 45 minutes", (HERE / "requirement.md").read_text() + "\nYou have 45 minutes"))


def controls(args, slot, source, images):
    """Bind each positive and unchanged parent to one scorer and the original database images."""
    arm = slot["arm"]
    root = args.output / "controls/grades"
    ref = read_json(root / ("reference-" + arm) / "grade.json")
    neg = read_json(root / f"{arm}-{slot['trial']}-1" / "grade.json")
    positive = repair_study.verdict(ref)
    negative = repair_study.verdict(neg)
    if (positive["kind"] != "passed" or ref["images"] != images or neg["images"] != images
            or ref["source"] != sha(HERE / (arm + ".cs")) or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(source) or negative["failed"] != "EV-23-1"
            or not neg["verdicts"]["reason"].startswith("document A expected")):
        raise ValueError(slot["name"])
    return dict(images=images, scorer=ref["scorer"], reference=ref["source"], positive=positive, control=negative)


def manifest(args, prepare=False):
    """Require the qualified controls, exact parents and only the declared dependency changes."""
    parent = BASE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    feeds = {arm: study.files(args.locked / arm / "feed") for arm in old["feeds"]}
    previous = read_json(BASE / "scratch/unrelated/manifest.json")["feeds"]
    for arm, prior in previous.items():
        changed = {k for k in prior if prior[k] != feeds[arm].get(k)}
        expected = {"lib/Cohesive.dll", "lib/Cohesive.xml"} if arm == "Cohesive" else set()
        if changed != expected or prior.keys() != feeds[arm].keys():
            raise ValueError(arm)
    for path, digest in old["sealed"].items():
        if sha(BASE / path) != digest:
            raise ValueError(path)
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Changed controls")
    records = []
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
            if hashes != study.files(expected):
                raise ValueError(name)
        records.append(dict(**slot, starter=sha(source), files=hashes, **grades))
    sealed = ("pool_study.py", "pools.py", "qualify_pools.py", "faults.json", "Pools.cs.txt",
              "Summary.cs.txt", "protocol.md", "computed.md", "sdk.txt", "reading.json",
              "requirement.md", "questions.md", "Conventional.cs", "Cohesive.cs", "read_pools.py",
              "../results/results.json", "../layers.py", "../scratch/unrelated/manifest.json")
    return dict(old, records=records, feeds=feeds, sdk=(HERE / "sdk.txt").read_text().strip(),
                previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
