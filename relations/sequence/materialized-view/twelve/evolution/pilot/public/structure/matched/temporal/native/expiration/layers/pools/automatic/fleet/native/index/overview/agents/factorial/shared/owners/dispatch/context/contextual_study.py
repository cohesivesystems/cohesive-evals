"""Repeat the stage 26 comparison with the same packets except for the contextual SDK."""
import argparse
import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import dispatch_study as prior
from dispatch_study import checks, context, fleet, groups, parent, schedule, starter, study
from contextual_controls import HERE, FAULTS, reference
from export_dispatch import parent_source

INDEX = HERE / "index.md"


def packet(base, target, arm):
    """Replace only the two discovery files on Cohesive, preserving the original guide prefix."""
    shutil.copytree(base, target)
    if arm == "Cohesive":
        guide = target / "work/SDK.md"
        old = (prior.baseline.HERE / "guide.md").read_text()
        text = guide.read_text()
        if not text.endswith(old):
            raise ValueError("Unexpected guide suffix")
        guide.write_text(text.removesuffix(old) + (HERE / "guide.md").read_text())
        shutil.copyfile(INDEX, target / "work/AGENTS.md")


def manifest(args, prepare=False):
    """Rebuild the allowed changes from the historical packet and fresh database controls."""
    path = prior.HERE / "manifest.json"
    old = read_json(path)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS
            or old["controller"] != sha(Path(context.CALIBRATION.__file__)) or INDEX.stat().st_size > context.LIMIT):
        raise ValueError("Controller drift")
    for key, digest in old["sealed"].items():
        if sha(prior.HERE / key) != digest:
            raise ValueError(key)
    feeds = {arm: study.files(args.locked / arm / "feed") for arm in old["feeds"]}
    for arm, before in old["feeds"].items():
        changed = {k for k, v in before.items() if feeds[arm].get(k) != v}
        allowed = {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"} if arm == "Cohesive" else set()
        if before.keys() != feeds[arm].keys() or changed != allowed:
            raise ValueError(arm)
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Fault controls changed")
    records = []
    for slot, prev in zip(schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        if (any(prev[k] != v for k, v in slot.items()) or study.files(base) != prev["files"]
                or sha(starter(None, slot)) != prev["starter"] or prev["starter"] != prev["files"]["work/Search.cs"]):
            raise ValueError(name)
        with patch.object(prior, "reference", reference):
            grades = prior.controls(args, slot, prev)
        if any(grades[k] != prev[k] for k in ("scorer", "positive", "control")):
            raise ValueError("Scoring drift")
        target = args.output / "packets" / name
        with TemporaryDirectory() as folder:
            expected = Path(folder) / name
            packet(base, expected, slot["arm"])
            if prepare:
                shutil.copytree(expected, target)
            files = study.files(target)
            if files != study.files(expected):
                raise ValueError(name)
        records.append(dict(prev, files=files, **grades))
    sealed = ("contextual_study.py", "contextual_controls.py", "sdk.txt", "guide.md", "index.md",
              "protocol.md", "faults.json", "../dispatch_study.py", "../dispatch26.py",
              "../export_dispatch.py", "Cohesive.cs.txt", "Measures.cs.txt")
    return dict(old, records=records, feeds=feeds, sdk=(HERE / "sdk.txt").read_text().strip(),
                previous=sha(path), sealed={p: sha(HERE / p) for p in sealed})


def validate(args):
    """Reject drift between fresh reconstruction and either manifest copy."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Packet drift")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "probe", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks(), patch.object(context, "INDEX", INDEX):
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
                evidence.export(args, schedule, parent_source, parent.original.result, validate)
