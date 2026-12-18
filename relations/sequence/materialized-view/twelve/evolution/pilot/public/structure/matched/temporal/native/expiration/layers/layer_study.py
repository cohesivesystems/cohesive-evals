"""Reuse the two-turn controller and archive exporter with sealed stage 22 changes."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import expiry_study as original
from expiry_study import study
from layers import BASE, HERE, checks, extend, repair_study, replace, starter
from qualify_layers import FAULTS


def packet(base, target, source):
    """Extend the inherited task without exposing the oracle, reference or review questions."""
    shutil.copytree(base, target)
    extend(target / "work")
    shutil.copyfile(source, target / "work/Search.cs")
    prompt = target / "prompt.md"
    text = replace(prompt.read_text(), "Implement stage 21", "Implement stage 22")
    text = replace(text, "working stage 20 application", "working stage 21 application")
    prompt.write_text(replace(text, "You have 45 minutes", (HERE / "requirement.md").read_text() + "\nYou have 45 minutes"))


def controls(args, slot, source, images):
    """Require all inherited checks before the applied change becomes observable."""
    arm = slot["arm"]
    root = args.output / "controls/grades"
    ref = read_json(root / ("reference-" + arm) / "grade.json")
    neg = read_json(root / f"{arm}-{slot['trial']}-1" / "grade.json")
    positive = repair_study.verdict(ref)
    negative = repair_study.verdict(neg)
    if (positive["kind"] != "passed" or ref["images"] != images or neg["images"] != images
            or ref["source"] != sha(HERE / (arm + ".cs")) or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(source) or negative["failed"] != "EV-22-1"
            or not neg["verdicts"]["reason"].startswith("document A expected")):
        raise ValueError(slot["name"])
    return dict(images=images, scorer=ref["scorer"], reference=ref["source"], positive=positive, control=negative)


def manifest(args, prepare=False):
    """Reject changes to the controller, packets, inherited checks, feed or qualified references."""
    parent = BASE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for arm, feed in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != feed:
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
    sealed = ("layer_study.py", "layers.py", "qualify_layers.py", "faults.json", "Layers.cs.txt",
              "requirement.md", "questions.md", "Conventional.cs", "Cohesive.cs", "read_layers.py",
              "../native/results/results.json", "../native/replay.json", "../native/replay_native.py")
    return dict(old, records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed})


def validate(args):
    """Use the original drift checks against the stage 22 manifest."""
    with patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest):
        original.validate(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
