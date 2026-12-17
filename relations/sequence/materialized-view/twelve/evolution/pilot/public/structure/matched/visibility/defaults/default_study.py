"""Repeat the frozen visibility study with default sharing and path-specific row diagnostics."""
import argparse
import asyncio
from pathlib import Path
import shutil
from types import SimpleNamespace

from cohesive_evals.evidence import dump, read_json, sha
from turn import files, verify
import visibility_study as prior

HERE = Path(__file__).resolve().parent
REVISION = "219beacd06674698cc36fccb55511fd7c3035ee2"


def expected(args):
    """Require the original schedule, prompts and projects. Allow only the two SDK artifacts."""
    prior.validate(SimpleNamespace(locked=args.original,output=args.previous,binary=args.binary,matched=args.matched))
    original = verify(args.original)
    old = read_json(prior.HERE/"manifest.json")
    feeds = {}
    for arm in ("Conventional","Cohesive"):
        if files(args.locked/(arm+"14")) != files(args.original/(arm+"14")):
            raise ValueError(arm)
        feeds[arm] = files(args.locked/arm/"feed")
        before = original["feeds"][arm]
        changed = {key for key in before.keys() | feeds[arm].keys() if before.get(key) != feeds[arm].get(key)}
        allowed = {"lib/Cohesive.Relations.dll","lib/Cohesive.Relations.xml"} if arm == "Cohesive" else set()
        if changed != allowed or before.keys() != feeds[arm].keys():
            raise ValueError(changed)
    records = old["records"]
    for row in records:
        arm = row["arm"]
        grades = args.controls/"grades"
        positive = read_json(grades/("reference-"+arm)/"grade.json")
        negative = read_json(grades/f"{arm}-{row['trial']}-1"/"grade.json")
        if (positive["source"] != row["reference"] or negative["source"] != row["starter"]
                or prior.verdict(positive,14,arm)["kind"] != "passed"
                or prior.verdict(negative,14,arm) != row["control"]
                or any(g[k] != row[k] for g in (positive,negative) for k in ("images","scorer"))):
            raise ValueError(row["name"])
        actual = files(args.output/"packets"/row["name"])
        if arm == "Cohesive":
            row["files"]["work/SDK.md"] = sha(HERE/"SDK.md")
        if row["files"] != actual:
            raise ValueError(row["name"])
    for key in ("feed.py", "Shared.cs.txt"):
        if sha(HERE.parent/"shared"/key) != read_json(HERE.parent/"shared/manifest.json")["sealed"][key]:
            raise ValueError(key)
    return dict(old, sdk=REVISION, feeds=feeds, previous=sha(prior.HERE/"manifest.json"),
                sealed={k:sha(HERE/k) for k in ("default_study.py","SDK.md")})


def validate(args):
    """Bind author and grading inputs to the same published manifest."""
    manifest = read_json(HERE/"manifest.json")
    if expected(args) != manifest or read_json(args.output/"packets/manifest.json") != manifest:
        raise ValueError("Changed shared preview inputs")


def prepare(args):
    """Copy the sealed stage 15 packets with only the revised Cohesive guide."""
    root = args.output/"packets"
    for slot in prior.schedule():
        target = root/slot["name"]
        shutil.copytree(args.previous/"packets"/slot["name"],target)
        if slot["arm"] == "Cohesive":
            shutil.copyfile(HERE/"SDK.md",target/"work/SDK.md")
    dump(root/"manifest.json",expected(args))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","validate","live","grade","export"))
    for key in ("matched","original","previous","locked","matrix","binary","controls","output"):
        parser.add_argument(key,type=lambda p:Path(p).resolve())
    options = parser.parse_args()
    if options.action == "prepare":
        prepare(options)
    else:
        validate(options)
        if options.action == "live":
            asyncio.run(prior.run(options))
        elif options.action == "grade":
            slots = list(prior.schedule())
            for i in range(0,len(slots),2):
                prior.grade_pair(options,slots[i:i+2])
        elif options.action == "export":
            import evidence
            options.archive = options.output/"results"
            evidence.export(options,prior.schedule,prior.base,prior.verdict,validate)
