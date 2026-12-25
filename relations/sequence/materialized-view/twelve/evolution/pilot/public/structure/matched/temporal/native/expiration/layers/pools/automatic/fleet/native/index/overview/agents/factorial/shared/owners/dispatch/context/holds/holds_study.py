"""Seal stage 27 packets and reuse checked project instruction delivery for paired sessions."""
import argparse
import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from extend27 import extend
from holds27 import FAULTS, HERE, checks, fleet, groups, prior as baseline, reference, replace, schedule, starter
from sharing import parent

context = parent.context
study = parent.study


def packet(base, target, source):
    """Advance the stage and starter with the public contract and unchanged verification mode."""
    shutil.copytree(base, target)
    shutil.copyfile(source, target / "work/Search.cs")
    extend(target / "work")
    prompt = target / "prompt.md"
    text = replace(prompt.read_text(), "Implement stage 26", "Implement stage 27")
    text = replace(text, "working stage 25 application", "working stage 26 application")
    addition = (HERE / "requirement.md").read_text() + "\nYou have 45 minutes"
    prompt.write_text(replace(text, "You have 45 minutes", addition))


def controls(args, slot, prior):
    """Check both grades against actual source hashes and the candidate's scorer."""
    root = args.output / "controls"
    arm = slot["arm"]
    key = "reference-" + arm
    ref = read_json(root / "grades" / key / "grade.json")
    neg = read_json(root / "grades" / slot["name"] / "grade.json")
    positive = fleet.repair_study.verdict(ref)
    negative = fleet.repair_study.verdict(neg)
    first, = [s for s in schedule() if s["arm"] == arm and (s["trial"], s["repeat"]) == (1, 1)]
    path = root / (key + ".cs")
    if (positive["kind"] != "passed" or ref["images"] != prior["images"] or neg["images"] != ref["images"]
            or path.read_text() != reference(starter(None, first).read_text(), arm)
            or ref["source"] != sha(path) or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(starter(None, slot)) or negative["failed"] != "EV-27-1"
            or neg["verdicts"]["reason"] != "hold at start"):
        raise ValueError(slot["name"])
    return dict(scorer=ref["scorer"], reference=ref["source"], positive=positive, control=negative)


def manifest(args, prepare=False):
    """Refuse parent, SDK, controller, scorer or staged file drift."""
    path = baseline.HERE / "manifest.json"
    old = read_json(path)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS
            or old["controller"] != sha(Path(context.CALIBRATION.__file__))):
        raise ValueError("Controller drift")
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
            raise ValueError(arm)
    for key, digest in old["sealed"].items():
        if sha(baseline.HERE / key) != digest:
            raise ValueError(key)
    parents = {r["name"]: r for r in old["records"]}
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json") or
            [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Unexpected fault results")
    records = []
    for slot in schedule():
        name = slot["name"]
        prior = parents[name]
        base = args.previous / "packets" / name
        if any(prior[k] != v for k, v in slot.items()) or study.files(base) != prior["files"]:
            raise ValueError(name)
        source = starter(args.matched, slot)
        target = args.output / "packets" / name
        with TemporaryDirectory() as folder:
            expected = Path(folder) / name
            packet(base, expected, source)
            if prepare:
                shutil.copytree(expected, target)
            files = study.files(target)
            if files != study.files(expected):
                raise ValueError(name)
        records.append(dict(prior, starter=sha(source), files=files, **controls(args, slot, prior)))
    sealed = ("holds27.py", "holds_study.py", "Checks.cs.txt", "reference27.py", "extend27.py",
              "protocol.md", "requirement.md", "faults.json", "../results/results.json", "../index.md",
              "../../dispatch26.py")
    return dict(old, records=records, previous=sha(path), sealed={p: sha(HERE / p) for p in sealed})


def validate(args):
    """Require the staged and committed manifests to match independently reconstructed inputs."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Packet drift")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "probe", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks(), patch.object(context, "INDEX", baseline.INDEX):
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
        else:
            validate(args)
            if args.action in ("probe", "live"):
                blocks = [[parent.delivery_slot(s) for s in pair] for pair in groups()]
                with patch.object(context, "groups", lambda: iter(blocks)):
                    asyncio.run(context.run(args))
            elif args.action == "grade":
                with patch.object(study, "evaluate", fleet.qualify17.evaluate):
                    for pair in groups():
                        study.grade_pair(args, pair)
            elif args.action == "export":
                import evidence
                args.archive = args.output / "results"
                evidence.export(args, schedule, starter, parent.original.result, validate)
