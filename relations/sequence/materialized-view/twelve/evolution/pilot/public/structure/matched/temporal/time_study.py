"""Prepare temporal packets and reuse the matched review controller and evidence exporter."""
import argparse
import asyncio
from hashlib import sha256
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from edition_study import result, study
from temporal import HERE, checks, extend
from temporal_refs import adapt, starter
from time_faults import FAULTS
from visibility import replace
import qualify17
import repair_study

PARENT = HERE.parent/"editions"


def packet(base, target, source):
    """Construct exactly one stage 19 starter without changing its inherited guide."""
    shutil.copytree(base, target)
    extend(target/"work")
    shutil.copyfile(source, target/"work/Search.cs")
    prompt = target/"prompt.md"
    text = replace(prompt.read_text(), "Implement stage 18", "Implement stage 19")
    text = replace(text, "working stage 16 application", "working stage 18 application")
    prompt.write_text(replace(text, "You have 45 minutes", (HERE/"requirement.md").read_text()+"\nYou have 45 minutes"))


def controls(args, slot, source, images):
    """Match positive and unchanged controls to the supplied starter and the exact driver."""
    arm = slot["arm"]
    root = args.output/"controls/grades"
    ref = read_json(root/("reference-"+arm)/"grade.json")
    neg = read_json(root/f"{arm}-{slot['trial']}-1"/"grade.json")
    text = adapt(starter(args.matched, dict(arm=arm, trial=1)).read_text(), arm)
    positive = repair_study.verdict(ref)
    baseline = repair_study.verdict(neg)
    if (positive["kind"] != "passed" or ref["images"] != images or neg["images"] != images
            or ref["source"] != sha256(text.encode()).hexdigest() or ref["scorer"] != neg["scorer"]
            or neg["source"] != sha(source) or baseline["failed"] != "EV-19-1"
            or not neg["verdicts"]["reason"].startswith("route A expected")):
        raise ValueError(slot["name"])
    return dict(images=images, scorer=ref["scorer"], reference=ref["source"], positive=positive, control=baseline)


def manifest(args, prepare=False):
    """Reject controller, input, schedule, qualification and review-instruction drift."""
    parent = PARENT/"manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous/"packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for arm, feed in old["feeds"].items():
        if study.files(args.locked/arm/"feed") != feed:
            raise ValueError(arm)
    for origin in (parent, study.HERE/"manifest.json", HERE.parent/"repair/manifest.json",
                   HERE.parent/"repair/capacity/manifest.json"):
        for key, digest in read_json(origin)["sealed"].items():
            if sha(origin.parent/key) != digest:
                raise ValueError(key)
    faults = read_json(args.output/"faults.json")
    if (faults != read_json(HERE/"faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Changed negative controls")
    records = []
    pairs = {}
    for slot, prior in zip(study.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous/"packets"/name
        if any(prior[k] != v for k,v in slot.items()) or study.files(base) != prior["files"]:
            raise ValueError(name)
        source = starter(args.matched, slot)
        target = args.output/"packets"/name
        grades = controls(args, slot, source, prior["images"])
        with TemporaryDirectory() as folder:
            expected = Path(folder)/name
            packet(base, expected, source)
            if prepare:
                shutil.copytree(expected, target)
            hashes = study.files(target)
            if hashes != study.files(expected) or hashes != pairs.setdefault((slot["arm"], slot["trial"]), hashes):
                raise ValueError(name)
        records.append(dict(**slot, starter=sha(source), files=hashes, **grades))
    sealed = ("time_study.py","temporal.py","temporal_refs.py","time_faults.py","faults.json",
              "Timeline.cs.txt","requirement.md","protocol.md","../editions/results/results.json")
    return dict(records=records, previous=sha(parent), sealed={k:sha(HERE/k) for k in sealed},
                **{k:old[k] for k in ("binary","image","tokens","seconds","model","sdk","feeds")})


def validate(args):
    """Require the same published and local hashes before dispatch, grading or export."""
    frozen = read_json(HERE/"manifest.json")
    if frozen != read_json(args.output/"packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Changed temporal study")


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
