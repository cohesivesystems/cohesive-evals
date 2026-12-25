"""Run the unchanged two-turn study controller against sealed fleet inputs."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import expiry_study as original
from expiry_study import study
from fleet import BASE, HERE, FAULTS, checks, reference, repair_study, starter
from pools import replace


def packet(base, target, source):
    """Change only the working implementation and the public requirement."""
    shutil.copytree(base, target)
    shutil.copyfile(source, target / "work/Search.cs")
    prompt = target / "prompt.md"
    text = replace(prompt.read_text(), "Implement stage 23", "Implement stage 24")
    text = replace(text, "working stage 22 application", "working stage 23 application")
    prompt.write_text(replace(text, "You have 45 minutes", (HERE / "requirement.md").read_text() + "\nYou have 45 minutes"))


def controls(args, slot, source, images):
    """Require reference success and an unchanged starter failing only at the new boundary."""
    arm = slot["arm"]
    root = args.output / "controls/grades"
    ref = read_json(root / ("reference-" + arm) / "grade.json")
    neg = read_json(root / f"{arm}-{slot['trial']}-1" / "grade.json")
    positive = repair_study.verdict(ref)
    negative = repair_study.verdict(neg)
    parent = starter(args.matched, dict(slot, trial=1))
    path = root.parent / ("reference-" + arm + ".cs")
    if (positive["kind"] != "passed" or ref["images"] != images or neg["images"] != images
            or path.read_text() != reference(parent.read_text(), arm)
            or ref["source"] != sha(path) or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(source) or negative["failed"] != "EV-24-1"
            or neg["verdicts"]["reason"] != "FleetPools contract"):
        raise ValueError(slot["name"])
    return dict(images=images, scorer=ref["scorer"], reference=ref["source"], positive=positive, control=negative)


def manifest(args, prepare=False):
    """Reject changes to the frozen parent packets, controls, dependencies or budget."""
    parent = BASE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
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
    sealed = ("fleet.py", "fleet_study.py", "faults.json", "Fleet.cs.txt", "Checks.cs.txt",
              "protocol.md", "requirement.md", "../results/results.json", "../../pools.py")
    return dict(old, records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
