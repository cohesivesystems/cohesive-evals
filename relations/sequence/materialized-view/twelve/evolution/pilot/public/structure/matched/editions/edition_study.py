"""Freeze and run the issued-edition cohort using the existing two-turn review controller."""
import argparse
import asyncio
from hashlib import sha256
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from editions import HERE, checks, extend
from edition_faults import FAULTS
from references import adapt, starter
from visibility import replace
import label_study as study
import qualify17
import repair_study

CAPACITY = HERE.parent/"repair/capacity"


def packet(base, target, source, arm):
    """Rebuild the author-only project and prompt from sealed stage 16 inputs."""
    shutil.copytree(base, target)
    extend(target/"work")
    shutil.copyfile(source, target/"work/Search.cs")
    prompt = target/"prompt.md"
    text = replace(prompt.read_text(), "Implement stage 16", "Implement stage 18")
    text = replace(text, "working stage 15 application", "working stage 16 application")
    heading = "## 1. Paged backfill"
    text = replace(text, heading, (CAPACITY/"host.md").read_text()+"\n"+heading)
    prompt.write_text(replace(text, "You have 45 minutes", (HERE/"requirement.md").read_text()+"\nYou have 45 minutes"))
    if arm == "Cohesive":
        guide = target/"work/SDK.md"
        old = """`SourceRows` limits both matching rows per table and rows per derived path.
Two baskets referencing one store can produce two Store path rows.
"""
        guide.write_text(replace(guide.read_text(), old, (CAPACITY/"limits.md").read_text()))


def manifest(args, prepare=False):
    """Require the exact controller, matched control grades, approved feed and reproducible packets."""
    previous = study.HERE/"manifest.json"
    old = read_json(previous)
    current = read_json(CAPACITY/"manifest.json")
    if (old != read_json(args.previous/"packets/manifest.json") or current["binary"] != sha(args.binary)
            or current["image"] != study.SDK or current["model"] != study.author_session.MODEL
            or current["tokens"] != study.CALIBRATION.limit or current["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller or packet origin changed")
    for arm, feed in current["feeds"].items():
        if study.files(args.locked/arm/"feed") != feed:
            raise ValueError(arm)
    for origin in (previous, CAPACITY/"manifest.json", CAPACITY.parent/"manifest.json"):
        for key, digest in read_json(origin)["sealed"].items():
            if sha(origin.parent/key) != digest:
                raise ValueError(key)
    faults = read_json(args.output/"faults.json")
    if (faults != read_json(HERE/"faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Fault checks changed")
    records = []
    pairs = {}
    for slot, prior in zip(study.schedule(), old["records"], strict=True):
        name, arm = slot["name"], slot["arm"]
        source = starter(args.matched, slot)
        base = args.previous/"packets"/name
        if prior["name"] != name or study.files(base) != prior["files"]:
            raise ValueError(name)
        grades = args.output/"controls/grades"
        ref = read_json(grades/("reference-"+arm)/"grade.json")
        neg = read_json(grades/f"{arm}-{slot['trial']}-1"/"grade.json")
        ref_text = adapt(starter(args.matched, dict(arm=arm, trial=1)).read_text(), arm)
        baseline = repair_study.verdict(neg)
        if (repair_study.verdict(ref)["kind"] != "passed" or ref["images"] != prior["images"]
                or ref["source"] != sha256(ref_text.encode()).hexdigest()
                or neg["source"] != sha(source) or baseline["failed"] != "EV-18-1"
                or not neg["verdicts"]["reason"].startswith("route A expected")
                or any(neg[k] != ref[k] for k in ("images", "scorer"))):
            raise ValueError(name)
        target = args.output/"packets"/name
        with TemporaryDirectory() as folder:
            expected = Path(folder)/name
            packet(base, expected, source, arm)
            if prepare:
                shutil.copytree(expected, target)
            hashes = study.files(target)
            if hashes != study.files(expected) or hashes != pairs.setdefault((arm, slot["trial"]), hashes):
                raise ValueError(name)
        records.append(dict(**slot, starter=sha(source), files=hashes, scorer=ref["scorer"],
                            images=ref["images"], reference=ref["source"], positive=repair_study.verdict(ref), control=baseline))
    sealed = ("edition_study.py", "editions.py", "references.py", "edition_faults.py", "faults.json",
              "protocol.md", "requirement.md", "Editions.cs.txt", "../labels/mutations.py")
    return dict(records=records, previous=sha(previous), capacity=sha(CAPACITY/"manifest.json"),
                sealed={key: sha(HERE/key) for key in sealed},
                **{k: current[k] for k in ("binary","image","tokens","seconds","model","sdk","feeds")})


def validate(args):
    """Refuse drift at dispatch, grading or export."""
    frozen = read_json(HERE/"manifest.json")
    if frozen != read_json(args.output/"packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Changed stage 18 experiment")


def result(grade, stage, name):
    """Use the extended ordered prefix when reconciling either checkpoint."""
    if grade["name"] != name or stage != 14:
        raise ValueError(name)
    return repair_study.verdict(grade)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare","validate","live","grade","export"))
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "prepare":
            dump(args.output/"packets/manifest.json", manifest(args, True))
        else:
            validate(args)
            if args.action == "live":
                asyncio.run(study.live(args))
            elif args.action == "grade":
                slots = list(study.schedule())
                with patch.object(study, "evaluate", qualify17.evaluate):
                    for i in range(0,len(slots),2):
                        study.grade_pair(args, slots[i:i+2])
            elif args.action == "export":
                import evidence
                args.archive = args.output/"results"
                evidence.export(args, study.schedule, starter, result, validate)
