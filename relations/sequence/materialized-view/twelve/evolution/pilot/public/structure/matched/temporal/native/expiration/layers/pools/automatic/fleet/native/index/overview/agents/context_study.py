"""Stage exact project instructions and verify per-thread delivery before authoring."""
import argparse
import asyncio
from contextvars import ContextVar
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import overview_study as previous
from overview_study import checks, original, prior, starter, study

HERE = Path(__file__).resolve().parent
INDEX = prior.HERE / "index.md"
LIMIT = 1024
ACTIVE = ContextVar("context_session")
CALIBRATION = study.agent_calibration
RPC = CALIBRATION.rpc


def groups():
    """Preserve the prior balanced groups, changing only the documentation treatment."""
    for block in previous.groups(True):
        yield [dict(s, name=s["name"].replace("Overview", "Agents"), variant="Agents")
               if s["variant"] == "Overview" else s for s in block]


def schedule():
    """Iterate all slots in dispatch order for export and grading."""
    for block in groups():
        yield from block


def manifest(args, prepare=False):
    """Verify the historical packets and allow only the single new file."""
    parent = prior.HERE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller drift")
    for path, digest in old["sealed"].items():
        if sha(prior.HERE / path) != digest:
            raise ValueError(path)
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
            raise ValueError(arm)
    if not 0 < INDEX.stat().st_size <= LIMIT:
        raise ValueError("Instruction budget")
    parents = {r["name"]: r for r in old["records"]}
    rows = []
    for slot in schedule():
        key = slot["name"].replace("Agents", "Cohesive")
        prev = parents[key]
        base = args.previous / "packets" / key
        target = args.output / "packets" / slot["name"]
        if (study.files(base) != prev["files"] or sha(starter(args.matched, slot)) != prev["starter"]
                or prev["starter"] != prev["files"]["work/Search.cs"]
                or any(prev[k] != v for k, v in slot.items() if k not in ("name", "variant"))):
            raise ValueError(key)
        expected = dict(prev["files"])
        if prepare:
            shutil.copytree(base, target)
        if slot["variant"] == "Agents":
            expected["work/AGENTS.md"] = sha(INDEX)
            if prepare:
                shutil.copyfile(INDEX, target / "work/AGENTS.md")
        if study.files(target) != expected:
            raise ValueError(slot["name"])
        rows.append(dict(prev, **slot, files=expected))
    sealed = ("context_study.py", "protocol.md", "../overview_study.py", "../../manifest.json", "../../index.md")
    return dict(old, records=rows, previous=sha(parent), controller=sha(Path(CALIBRATION.__file__)),
                sealed={p: sha(HERE / p) for p in sealed})


def validate(args):
    """Reject changed controller, dependencies, prompts or packet contents."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Context packet drift")


def receipt(slot, work, sources):
    """Require the exact staged instruction source and forbid inherited documents."""
    enabled = slot["variant"] == "Agents"
    path = work / "AGENTS.md"
    if sources != (["/work/AGENTS.md"] if enabled else []):
        raise ValueError(f"Unexpected instruction sources for {slot['name']}")
    if path.exists() != enabled or (enabled and sha(path) != sha(INDEX)):
        raise ValueError("Changed instruction file")
    return dict(name=slot["name"], sources=sources, limit=LIMIT if enabled else 0,
                digest=sha(path) if enabled else None)


async def checked_rpc(app, serial, method, params):
    """Check the actual thread response before returning a handle to the original controller."""
    if method != "thread/start":
        return await RPC(app, serial, method, params)
    slot, work, output = ACTIVE.get()
    if slot["variant"] == "Agents":
        params = dict(params, config=dict(params.get("config") or {}, project_doc_max_bytes=LIMIT))
    result = await RPC(app, serial, method, params)
    dump(output, receipt(slot, work, result["instructionSources"]))
    return result


async def attempt(args, slot, probe=False):
    """Bind the check to just this asynchronous session, optionally starting no model turn."""
    name = slot["name"]
    root = args.output / ("probe" if probe else "live") / name
    work = root / "work"
    token = ACTIVE.set((slot, work, root / "delivery.json"))
    try:
        if probe:
            shutil.copytree(args.output / "packets" / name / "work", work)
            feed = args.locked / slot["arm"] / "feed"
            async with CALIBRATION.controller(work, args.binary, study.author_session.MODEL, None,
                                              writable=True, image=study.SDK, extra_args=["-v", f"{feed}:/feed:ro"]):
                return
        await study.attempt(args, slot)
    finally:
        ACTIVE.reset(token)


async def run(args):
    """Preflight one representative triple or dispatch the complete sealed schedule."""
    probe = args.action == "probe"
    (args.output / ("probe" if probe else "live")).mkdir()
    with patch.object(CALIBRATION, "rpc", checked_rpc):
        for block in groups():
            results = await asyncio.gather(*(attempt(args, s, probe) for s in block), return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            if probe:
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "probe", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
        else:
            validate(args)
            if args.action in ("probe", "live"):
                asyncio.run(run(args))
            elif args.action == "grade":
                with patch.object(previous, "schedule", lambda control: schedule()):
                    args.control = True
                    previous.grade(args)
            elif args.action == "export":
                import evidence
                args.archive = args.output / "results"
                evidence.export(args, schedule, starter, original.result, validate)
