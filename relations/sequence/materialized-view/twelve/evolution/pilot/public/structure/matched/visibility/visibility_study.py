"""Use the prevention controller with a stage 14 starter and separate per-output visibility."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil

from baseline import apply_guide
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from qualify_visibility import base
import study
from turn import files, verify
from visibility import evaluate, extend, checks, EXTRA

HERE = Path(__file__).resolve().parent


def schedule():
    """Preserve the prior balance and pair identities with the stage 14 grading project."""
    for slot in study.plan():
        yield dict(slot, stage=14)


def verdict(grade, stage, name):
    """Validate the exact pass prefix and preserve unobserved outcomes separately."""
    if grade["kind"] not in ("behavior","passed","readback"):
        return study.result(grade, stage, name)
    ids = list(checks(14))+list(EXTRA)
    observed = grade["verdicts"]
    failed = observed["failed"]
    passed = ids[:ids.index(failed)] if failed else ids
    if (observed["passed"] != passed or bool(failed) != (grade["kind"] == "behavior")
            or grade["kind"] == "passed" and not grade.get("reopened")):
        raise ValueError(name)
    return dict(kind=grade["kind"], passed=len(passed), failed=failed, reopened=grade.get("reopened"))


def prepare(args):
    """Require both positive and negative controls before constructing private packets."""
    parent = verify(args.locked)
    root = args.output/"packets"
    records = []
    for slot in schedule():
        name, arm = slot["name"], slot["arm"]
        source = base(args.matched,slot)
        grades = args.controls/"grades"
        pos = read_json(grades/("reference-"+arm)/"grade.json")
        neg = read_json(grades/f"{arm}-{slot['trial']}-1"/"grade.json")
        if (verdict(pos,14,name)["kind"] != "passed" or verdict(neg,14,name)["failed"] != "EV-15-1"
                or neg["source"] != sha(source) or not neg["verdicts"]["reason"].startswith("route A expected")
                or any(pos[k] != neg[k] for k in ("scorer","images"))):
            raise ValueError(name)
        packet = args.locked/(arm+"14")
        work = root/name/"work"
        shutil.copytree(packet/"work",work)
        extend(work)
        shutil.copyfile(source,work/"Search.cs")
        apply_guide(args.matched,work,arm)
        prior = (packet/"request.md").read_text()
        intro = (study.HERE/"draft.md").read_text().replace("stage 12","stage 15").replace("stage 11","stage 14")
        prompt = intro+"\n"+prior[prior.index("## 1. Paged backfill"):]+"\n"+(HERE/"requirement.md").read_text()
        (root/name/"prompt.md").write_text(CALIBRATION.prompt(prompt))
        records.append(dict(**slot,starter=sha(source),files=files(root/name),scorer=pos["scorer"],
                            images=pos["images"],reference=pos["source"],control=verdict(neg,14,name)))
    dump(root/"manifest.json",dict(records=records,model=study.author_session.MODEL,
         parent=sha(args.locked/"manifest.json"),binary=parent["execServer"],image=study.SDK,
         tokens=CALIBRATION.limit,seconds=study.author_session.SECONDS,
         sealed={k:sha(HERE/k) for k in ("requirement.md","protocol.md","visibility_study.py","visibility.py",
             "qualify_visibility.py","Visibility.cs.txt","../prevention/study.py",
             "../prevention/draft.md","../prevention/verify.md")}))


def validate(args):
    """Recheck private files, protocol, execution helper and frozen SDK before dispatch."""
    verify(args.locked)
    root = args.output/"packets"
    frozen = read_json(HERE/"manifest.json")
    if (frozen != read_json(root/"manifest.json") or sha(args.binary) != frozen["binary"]
            or frozen["parent"] != sha(args.locked/"manifest.json") or frozen["image"] != study.SDK
            or frozen["tokens"] != CALIBRATION.limit or frozen["seconds"] != study.author_session.SECONDS
            or frozen["model"] != study.author_session.MODEL):
        raise ValueError("Changed visibility study")
    for path,digest in frozen["sealed"].items():
        if sha(HERE/path) != digest:
            raise ValueError(path)
    for slot,row in zip(schedule(),frozen["records"],strict=True):
        if (any(row[k] != v for k,v in slot.items()) or files(root/slot["name"]) != row["files"]
                or sha(base(args.matched,slot)) != row["files"]["work/Search.cs"]):
            raise ValueError(slot)


def grade_pair(args, pair):
    """Grade both checkpoints independently using the hidden fixture."""
    for phase in ("draft","final"):
        root = args.output/phase
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(evaluate,args.locked,args.matrix,root,s,root/"grades"/s["name"]) for s in pair]
            for task in futures:
                task.result()


async def run(args):
    """Dispatch each fresh author once. Grading is separate from model access."""
    (args.output/"live").mkdir()
    slots = list(schedule())
    for i in range(0,len(slots),4):
        outcomes = await asyncio.gather(*(study.attempt(args,s) for s in slots[i:i+4]),return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome,BaseException):
                raise outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","validate","live","grade","export"))
    for key in ("matched","locked","matrix","binary","controls","output"):
        parser.add_argument(key,type=lambda p:Path(p).resolve())
    options = parser.parse_args()
    if options.action == "prepare":
        prepare(options)
    else:
        validate(options)
        if options.action == "live":
            asyncio.run(run(options))
        elif options.action == "grade":
            slots = list(schedule())
            for i in range(0,len(slots),2):
                grade_pair(options,slots[i:i+2])
        elif options.action == "export":
            import evidence
            options.archive = options.output/"results"
            evidence.export(options, schedule, base, verdict, validate)
