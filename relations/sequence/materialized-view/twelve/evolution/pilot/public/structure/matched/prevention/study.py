"""Freeze paired cancellation changes and grade sealed drafts without reviewer feedback."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import shutil

import agent_calibration
import author_session
from baseline import apply_guide
from budget import CALIBRATION
from cohesive_evals.evidence import read_json, dump, sha
from evaluate import evaluate
from report import result
from session import turn
from turn import files, verify, SDK

HERE = Path(__file__).resolve().parent
ARMS = ("Conventional", "Cohesive")


def plan():
    """Repeat four independent starter pairs, reversing within-pair order on repeat."""
    rng = random.Random(166412)
    for repeat in (1, 2):
        trials = [1, 2, 3, 4]
        rng.shuffle(trials)
        for trial in trials:
            for arm in ARMS if (trial + repeat) % 2 else ARMS[::-1]:
                yield dict(name=f"{arm}-{trial}-{repeat}", arm=arm, trial=trial, repeat=repeat, stage=12)


def starter(matched, slot):
    """Resolve a stage 11 cumulative application with a complete historical pass."""
    folder = matched/"chains/results"
    name = "gpt-{arm}-cumulative-11-{trial}".format(**slot)
    row, = [r for r in read_json(folder/"results.json")["runs"] if r["name"] == name]
    path = folder/(name+".cs")
    if (sha(path) != row["source"] or row["kind"] != "passed"
            or row["passed"] != 28 or not row["reopened"]):
        raise ValueError(name)
    return path


def seal(source, folder, name):
    """Copy only a bounded regular application file and issue the grading receipt."""
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 500_000:
        raise ValueError(name)
    folder.mkdir(parents=True)
    shutil.copyfile(source, folder/"submission.cs")
    dump(folder/"receipt.json", dict(name=name, source=sha(folder/"submission.cs")))


def grade(args, phase, slots):
    """Grade two isolated applications at a time against the frozen scorer."""
    def one(slot):
        """Run the trusted stage 12 grader on the selected checkpoint."""
        name = slot["name"]
        root = args.output/phase
        evaluate(args.locked, args.matrix, root, slot, root/"grades"/name)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one, slots))


def controls(args):
    """Measure the untouched starters under the new contract before issuing tasks."""
    verify(args.locked)
    slots = [slot for slot in plan() if slot["repeat"] == 1]
    for slot in slots:
        name = slot["name"]
        seal(starter(args.matched, slot), args.output/"control"/name, name)
    grade(args, "control", slots)


def prepare(args):
    """Require identical overflow controls at the new check and bind all author inputs."""
    parent = verify(args.locked)
    root = args.output/"packets"
    records = []
    for slot in plan():
        arm, name = slot["arm"], slot["name"]
        source = starter(args.matched, slot)
        folder = args.output/"control/grades"/f"{arm}-{slot['trial']}-1"
        baseline = read_json(folder/"grade.json")
        log = (folder/"runtime.log").read_text()
        if (baseline["source"] != sha(source) or baseline["kind"] != "runtime"
                or "source row limit" not in log.lower() or "Program.cs:line 701" not in log):
            raise ValueError(name)
        packet = args.locked/(arm+"12")
        work = root/name/"work"
        shutil.copytree(packet/"work", work)
        shutil.copyfile(source, work/"Search.cs")
        apply_guide(args.matched, work, arm)
        text = (packet/"request.md").read_text()
        prompt = (HERE/"draft.md").read_text()+"\n"+text[text.index("## 1. Paged backfill"):]
        (root/name/"prompt.md").write_text(CALIBRATION.prompt(prompt))
        records.append(dict(**slot, starter=sha(source), files=files(root/name),
                            scorer=baseline["scorer"], images=baseline["images"],
                            control="source row limit at EV-12-1"))
    dump(root/"manifest.json", dict(records=records, model=author_session.MODEL,
         tokens=CALIBRATION.limit, seconds=author_session.SECONDS, binary=parent["execServer"],
         image=SDK, parent=sha(args.locked/"manifest.json"),
         sealed={f:sha(HERE/f) for f in ("draft.md","verify.md","study.py","protocol.md")}))


def validate(args):
    """Reject changes to the sealed packets, tools, limits or participant applications."""
    verify(args.locked)
    root = args.output/"packets"
    manifest = read_json(HERE/"manifest.json")
    if (manifest != read_json(root/"manifest.json") or manifest["binary"] != sha(args.binary)
            or manifest["parent"] != sha(args.locked/"manifest.json") or manifest["image"] != SDK
            or manifest["tokens"] != CALIBRATION.limit or manifest["seconds"] != author_session.SECONDS
            or manifest["model"] != author_session.MODEL):
        raise ValueError("Changed study settings")
    for path, digest in manifest["sealed"].items():
        if sha(HERE/path) != digest:
            raise ValueError(path)
    for slot, row in zip(plan(), manifest["records"], strict=True):
        if (any(row[k] != v for k,v in slot.items()) or files(root/slot["name"]) != row["files"]
                or sha(starter(args.matched, slot)) != row["files"]["work/Search.cs"]):
            raise ValueError(slot)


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
            stop = await turn(controller, 6, (HERE/"verify.md").read_text(), target/"verify", start)
    seal(work/"Search.cs", args.output/"final"/name, name)
    print(name, stop, flush=True)


async def run(args):
    """Start each slot once and keep grading separate from authoring."""
    validate(args)
    (args.output/"live").mkdir()
    slots = list(plan())
    for i in range(0, len(slots), 4):
        outcomes = await asyncio.gather(*(attempt(args,s) for s in slots[i:i+4]), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("controls","prepare","validate","live","grade"))
    for key in ("matched", "locked", "matrix", "binary", "output"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    options = parser.parse_args()
    if options.action == "live":
        asyncio.run(run(options))
    elif options.action == "grade":
        validate(options)
        for checkpoint in ("draft", "final"):
            grade(options, checkpoint, list(plan()))
    else:
        {"controls":controls, "prepare":prepare, "validate":validate}[options.action](options)
