"""Seal stage 16 inputs and vary only the second-turn review request within starter."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from labels import checks, evaluate, extend, EXTRA, replace
from qualify_labels import starter
import study
from study import agent_calibration, author_session, CALIBRATION, seal, SDK, turn
from turn import files
import visibility_study

HERE = Path(__file__).resolve().parent
SDK_REVISION = "33f1f16277863384a5a142cdd3202ae51a9c27ec"


def schedule():
    """Balance review assignments within each stack and replicate in reverse order."""
    for slot in visibility_study.schedule():
        exercise = (slot["trial"] <= 2) == (slot["repeat"] == 1)
        yield dict(slot, condition="exercise" if exercise else "build")


def verdict(grade, stage, name):
    """Keep the complete observed prefix and separate blocked checkpoints."""
    if grade["kind"] not in ("behavior", "passed", "readback"):
        return study.result(grade, stage, name)
    ids = list(checks(14)) + list(EXTRA)
    observed = grade["verdicts"]
    failed = observed["failed"]
    passed = ids[:ids.index(failed)] if failed else ids
    if (observed["passed"] != passed or bool(failed) != (grade["kind"] == "behavior")
            or grade["kind"] == "passed" and not grade.get("reopened")):
        raise ValueError(name)
    return dict(kind=grade["kind"], passed=len(passed), failed=failed, reopened=grade.get("reopened"))


def manifest(args, prepare=False):
    """Check controls, frozen author inputs and equal first turns before dispatch."""
    parent = args.matched/"visibility/inferred/manifest.json"
    previous = read_json(parent)
    if (previous != read_json(args.previous/"packets/manifest.json") or sha(args.binary) != previous["binary"]
            or SDK != previous["image"] or author_session.MODEL != previous["model"]
            or CALIBRATION.limit != previous["tokens"] or author_session.SECONDS != previous["seconds"]):
        raise ValueError("Changed controller or budget")
    feeds = {}
    for arm in study.ARMS:
        feeds[arm] = files(args.locked/arm/"feed")
        old = previous["feeds"][arm]
        changed = {k for k in old if old[k] != feeds[arm].get(k)}
        if old.keys() != feeds[arm].keys() or changed - {"lib/Cohesive.Relations.dll","lib/Cohesive.Relations.xml"}:
            raise ValueError(arm)
        if bool(changed) != (arm == "Cohesive"):
            raise ValueError(arm)
    records = []
    first = {}
    for slot, old in zip(schedule(), previous["records"], strict=True):
        name, arm = slot["name"], slot["arm"]
        source = starter(args.matched,slot)
        grades = args.output/"controls/grades"
        pos = read_json(grades/("reference-"+arm)/"grade.json")
        neg = read_json(grades/f"{arm}-{slot['trial']}-1"/"grade.json")
        if (verdict(pos,14,name)["kind"] != "passed" or verdict(neg,14,name)["failed"] != "EV-16-1"
                or neg["source"] != sha(source) or not neg["verdicts"]["reason"].startswith("route A expected")
                or any(pos[k] != neg[k] for k in ("scorer","images"))):
            raise ValueError(name)
        base = args.previous/"packets"/name
        target = args.output/"packets"/name
        if old["name"] != name or files(base) != old["files"]:
            raise ValueError(name)
        if prepare:
            shutil.copytree(base,target)
            extend(target/"work")
            shutil.copyfile(source,target/"work/Search.cs")
            prompt = (base/"prompt.md").read_text().replace("Implement stage 15","Implement stage 16")
            prompt = replace(prompt,"working stage 14 application","working stage 15 application")
            text = (HERE/"requirement.md").read_text()
            (target/"prompt.md").write_text(replace(prompt,"You have 45 minutes",text+"\nYou have 45 minutes"))
        hashes = files(target)
        if first.setdefault((arm,slot["trial"]),hashes) != hashes or hashes["work/Search.cs"] != sha(source):
            raise ValueError(name)
        records.append(dict(**slot,starter=sha(source),files=hashes,scorer=pos["scorer"],
                            images=pos["images"],reference=pos["source"],control=verdict(neg,14,name)))
    sealed = ("label_study.py","labels.py","qualify_labels.py","Labels.cs.txt","requirement.md","protocol.md",
              "build.md","exercise.md","../visibility/visibility.py","../visibility/Visibility.cs.txt",
              "../visibility/visibility_study.py","../prevention/study.py","../prevention/evidence.py")
    return dict(records=records,previous=sha(parent),sdk=SDK_REVISION,feeds=feeds,
                sealed={k:sha(HERE/k) for k in sealed},
                **{k:previous[k] for k in ("binary","tokens","seconds","image","model")})


def validate(args):
    """Reject any drift between qualification, dispatch and grading."""
    frozen = read_json(HERE/"manifest.json")
    if frozen != manifest(args) or frozen != read_json(args.output/"packets/manifest.json"):
        raise ValueError("Changed labels experiment")


def grade_pair(args, pair):
    """Run paired fixtures independently for each sealed checkpoint."""
    for phase in ("draft","final"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda slot: evaluate(args,args.output/phase,slot), pair))


async def attempt(args, slot):
    """Snapshot the complete first draft before allowing verification in the same context."""
    name = slot["name"]
    packet = args.output/"packets"/name
    target = args.output/"live"/name
    work = target/"work"
    shutil.copytree(packet/"work", work)
    feed = args.locked/slot["arm"]/"feed"
    async with agent_calibration.controller(work, args.binary, author_session.MODEL, None,
            writable=True, image=SDK, extra_args=["-v", f"{feed}:/feed:ro"]) as controller:
        start = asyncio.get_running_loop().time()
        stop = await turn(controller, 5, (packet/"prompt.md").read_text(), target/"draft", start)
        seal(work/"Search.cs", args.output/"draft"/name, name)
        dump(target/"seal.json", dict(events=sha(target/"draft/events.jsonl"), source=sha(work/"Search.cs")))
        if stop == "completed":
            stop = await turn(controller, 6, (HERE/(slot["condition"]+".md")).read_text(), target/"verify", start)
    seal(work/"Search.cs", args.output/"final"/name, name)
    print(name, stop, flush=True)


async def live(args):
    """Use the same four-way dispatch and never silently replace a stopped author."""
    (args.output/"live").mkdir()
    slots = list(schedule())
    for index in range(0,len(slots),4):
        results = await asyncio.gather(*(attempt(args,s) for s in slots[index:index+4]),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException):
                raise result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","validate","live","grade","export"))
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key,type=Path)
    options = parser.parse_args()
    if options.action == "prepare":
        dump(options.output/"packets/manifest.json",manifest(options,True))
    else:
        validate(options)
        if options.action == "live":
            asyncio.run(live(options))
        elif options.action == "grade":
            slots = list(schedule())
            for i in range(0,len(slots),2):
                grade_pair(options,slots[i:i+2])
        elif options.action == "export":
            import evidence
            options.archive = options.output/"results"
            evidence.export(options,schedule,starter,verdict,validate)
