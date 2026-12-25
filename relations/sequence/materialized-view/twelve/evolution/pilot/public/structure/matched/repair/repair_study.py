"""Freeze matched reviews and seal each diagnosis before repair without grader feedback."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import random
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from qualify17 import IDS, evaluate
from study import agent_calibration, author_session, CALIBRATION, seal, SDK, turn
from turn import files
from variants import ARMS, CASES, HERE, original, variant

POLICY = {
    "build": "Inspect and build only. Do not run the application, examples, scripts that simulate behavior, or tests.",
    "exercise": "Also write and run small executable offline checks of actual application behavior. Keep temporary checks outside the application project."
}


def schedule():
    """Cross every source with both instructions twice, counterbalancing order."""
    rng = random.Random(166417)
    cases = list(CASES)
    rng.shuffle(cases)
    number = 0
    for repeat in (1,2):
        for case in (cases if repeat == 1 else reversed(cases)):
            flip = (cases.index(case) + repeat) % 2
            for i, condition in enumerate(list(POLICY)[::1 if flip else -1]):
                for arm in ARMS if (cases.index(case)+i)%2 else ARMS[::-1]:
                    number += 1
                    yield dict(name=f"review-{number:02}",arm=arm,case=case,condition=condition,repeat=repeat)


def verdict(grade):
    """Validate the exact observed prefix, without imputing outcomes after failure."""
    kind = grade["kind"]
    if kind not in ("behavior","passed","readback"):
        if kind not in ("build","runtime","unsupported"):
            raise ValueError(kind)
        return dict(kind=kind,passed=None,failed=None)
    v = grade["verdicts"]
    failed = v["failed"]
    end = IDS.index(failed) if failed else len(IDS)
    if (tuple(v["passed"]) != IDS[:end] or (kind == "behavior") != bool(failed)
            or kind == "passed" and not grade.get("reopened")):
        raise ValueError(grade["name"])
    return dict(kind=kind,passed=end,failed=failed,reopened=grade.get("reopened"))


def inputs(args, prepare=False):
    """Require matched control outcomes, the prior SDK feed and untouched support files."""
    parent = args.matched/"labels/manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous/"packets/manifest.json") or SDK != old["image"]
            or sha(args.binary) != old["binary"] or author_session.MODEL != old["model"]
            or CALIBRATION.limit != old["tokens"] or author_session.SECONDS != old["seconds"]):
        raise ValueError("Stage 16 controller changed")
    for arm in ARMS:
        if files(args.locked/arm/"feed") != old["feeds"][arm]:
            raise ValueError(arm)
    records = []
    for slot in schedule():
        arm, case = slot["arm"], slot["case"]
        base = arm+"-1-1"
        template = args.previous/"packets"/base
        record, = [r for r in old["records"] if r["name"] == base]
        if files(template) != record["files"]:
            raise ValueError(base)
        source, lines = variant(args.matched,arm,case)
        control = arm+"-"+case
        grade = read_json(args.output/"controls/grades"/control/"grade.json")
        result = verdict(grade)
        if (grade["name"] != control or grade["source"] != sha256(source.encode()).hexdigest()
                or result["kind"] != ("passed" if case == "clean" else "behavior")
                or result["failed"] != CASES[case] or grade["images"] != record["images"]):
            raise ValueError(control)
        packet = args.output/"packets"/slot["name"]
        if prepare:
            shutil.copytree(template/"work",packet/"work")
            (packet/"work/Search.cs").write_text(source)
            prior = (template/"prompt.md").read_text()
            intro = (HERE/"review.md").read_text().replace("{condition}",POLICY[slot["condition"]])
            (packet/"prompt.md").write_text(intro+"\n"+prior[prior.index("## 1. Paged backfill"):])
        current = files(packet)
        expected = dict(record["files"])
        expected.update({"work/Search.cs":grade["source"],"prompt.md":current["prompt.md"]})
        if current != expected:
            raise ValueError(slot["name"])
        records.append(dict(**slot,files=current,lines=lines,baseline=result,original=sha(original(args.matched,arm)),
                            scorer=grade["scorer"],images=grade["images"]))
    sealed = ("review.md","repair.md","protocol.md","variants.py","qualify17.py","Probe17.cs.txt",
              "repair_study.py","../labels/labels.py","../labels/Labels.cs.txt","../visibility/visibility.py",
              "../visibility/Visibility.cs.txt","../defects/session.py","../defects/symptoms.py")
    return dict(records=records,parent=sha(parent),sealed={k:sha(HERE/k) for k in sealed},
                **{k:old[k] for k in ("image","tokens","seconds","model","binary","sdk","feeds")})


def validate(args):
    """Reject input drift before dispatch, grading or export."""
    frozen = read_json(HERE/"manifest.json")
    if frozen != read_json(args.output/"packets/manifest.json") or frozen != inputs(args):
        raise ValueError("Changed stage 17 experiment")


def check_files(packet, work, repair=False):
    """Allow build products but reject modifications to protected participant inputs."""
    for path in (packet/"work").iterdir():
        if repair and path.name == "Search.cs":
            continue
        actual = work/path.name
        if actual.is_symlink() or sha(actual) != sha(path):
            raise ValueError(actual)


async def attempt(args, slot):
    """Retain one author context and seal the unchanged implementation before the repair turn."""
    name = slot["name"]
    packet = args.output/"packets"/name
    target = args.output/"live"/name
    work = target/"work"
    shutil.copytree(packet/"work",work)
    feed = args.locked/slot["arm"]/"feed"
    async with agent_calibration.controller(work,args.binary,author_session.MODEL,None,
            writable=True,image=SDK,extra_args=["-v",f"{feed}:/feed:ro"]) as controller:
        start = asyncio.get_running_loop().time()
        first = target/"diagnosis"
        stop = await turn(controller,5,(packet/"prompt.md").read_text(),first,start)
        check_files(packet,work)
        dump(target/"seal.json",dict(initial=sha(work/"Search.cs"),diagnosis=sha(first/"events.jsonl")))
        if stop == "completed":
            prompt = (HERE/"repair.md").read_text().replace("{condition}",POLICY[slot["condition"]])
            stop = await turn(controller,6,prompt,target/"repair",start)
    check_files(packet,work,True)
    seal(work/"Search.cs",args.output/"final"/name,name)
    print(name,stop,flush=True)


async def live(args):
    """Dispatch each scheduled session once with four concurrent authors."""
    (args.output/"live").mkdir()
    slots = list(schedule())
    for i in range(0,len(slots),4):
        outcomes = await asyncio.gather(*(attempt(args,s) for s in slots[i:i+4]),return_exceptions=True)
        for item in outcomes:
            if isinstance(item,BaseException):
                raise item


def grade_pair(args,pair):
    """Grade completed submissions in two private fixtures."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda slot: evaluate(args,args.output/"final",slot),pair))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","validate","live","grade","export"))
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        dump(args.output/"packets/manifest.json",inputs(args,True))
    else:
        validate(args)
        if args.action == "live":
            asyncio.run(live(args))
        elif args.action == "grade":
            slots = list(schedule())
            for index in range(0,len(slots),2):
                grade_pair(args,slots[index:index+2])
        elif args.action == "export":
            from repair_results import export
            export(args)
