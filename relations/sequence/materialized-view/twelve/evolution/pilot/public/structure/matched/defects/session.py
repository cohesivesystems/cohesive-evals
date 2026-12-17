"""Run the sealed diagnosis and repair in one context with no feedback between turns."""
import argparse
import asyncio
import json
from pathlib import Path
import shutil

import agent_calibration
import author_session
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from evaluate import evaluate
from seeds import schedule
from turn import files, verify, SDK

HERE = Path(__file__).resolve().parent


def args_schedule(args):
    """Select the explicit study schedule independently of participant files."""
    if args.incidents:
        from symptoms import schedule as incident_schedule
        return list(incident_schedule())
    return list(schedule())


def validate(args):
    """Check all packets and support files before launching any session."""
    parent = verify(args.locked)
    manifest = read_json(args.packets/"manifest.json")
    if (manifest["parent"] != sha(args.locked/"manifest.json") or manifest["schedule"] != args_schedule(args)
            or manifest["model"] != author_session.MODEL or manifest["image"] != SDK
            or manifest["tokens"] != CALIBRATION.limit or manifest["seconds"] != author_session.SECONDS
            or manifest["binary"] != sha(args.binary) or parent["execServer"] != manifest["binary"]):
        raise ValueError("Changed study settings")
    for key, digest in manifest["sealed"].items():
        if sha(HERE/key) != digest:
            raise ValueError(key)
    for slot, record in zip(args_schedule(args), manifest["controls"]):
        name = slot["name"]
        if (any(record[k] != v for k, v in slot.items()) or files(args.packets/name) != record["files"]
                or record["files"]["work/Search.cs"] != record["supplied"]):
            raise ValueError(name)


async def turn(controller, number, prompt, phase, start):
    """Use the shared wall deadline and the controller's cumulative thread token counter."""
    app, _, thread, env, _ = controller
    phase.mkdir()
    answer = await agent_calibration.rpc(app, number, "turn/start", dict(
        threadId=thread, environments=env, sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
        input=[dict(type="text", text=prompt, text_elements=[])]))
    record = await author_session.observe(app, thread, answer["turn"]["id"], phase, start, CALIBRATION)
    dump(phase/"session.json", record)
    if record["stop"] not in ("completed", "token-budget", "wall-budget"):
        raise RuntimeError(f"Interrupted {phase}")
    return record["stop"]


async def attempt(args, slot):
    """Seal the diagnosis before requesting a repair and submit only the application file."""
    name, arm = slot["name"], slot["arm"]
    packet = args.packets / name
    target = args.output / "live" / name
    work = target / "work"
    shutil.copytree(packet/"work", work)
    feed = args.locked / arm / "feed"
    async with agent_calibration.controller(work, args.binary, author_session.MODEL, None,
            writable=True, image=SDK, extra_args=["-v", f"{feed}:/feed:ro"]) as controller:
        start = asyncio.get_running_loop().time()
        first = target / "diagnosis"
        stop = await turn(controller, 5, (packet/"prompt.md").read_text(), first, start)
        edited = any(e["params"]["item"]["type"] == "fileChange"
                     for e in map(json.loads, (first/"events.jsonl").read_text().splitlines())
                     if e["method"] == "item/completed")
        if edited or files(work) != files(packet/"work"):
            raise ValueError(f"Changed inputs during diagnosis in {name}")
        dump(target/"seal.json", dict(diagnosis=sha(first/"events.jsonl"), initial=sha(work/"Search.cs")))
        if stop == "completed":
            stop = await turn(controller, 6, (HERE/"repair.md").read_text(), target/"repair", start)
    app = work/"Search.cs"
    if work.is_symlink() or app.is_symlink() or not app.is_file() or app.stat().st_size > 500_000:
        raise ValueError(name)
    shutil.copyfile(app, target/"submission.cs")
    dump(target/"receipt.json", dict(name=name, source=sha(target/"submission.cs"), stop=stop))
    print("sealed", name, stop, flush=True)


async def run(args):
    """Run fresh pairs once and grade only after authoring is complete."""
    args.output.mkdir()
    slots = list(args_schedule(args))
    for i in range(0, len(slots), 4):
        results = await asyncio.gather(*(attempt(args, s) for s in slots[i:i+4]), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result
    validate(args)
    for i in range(0, len(slots), 2):
        await asyncio.gather(*(asyncio.to_thread(evaluate, args.locked, args.matrix, args.output/"live",
                              s, args.output/"grades"/s["name"]) for s in slots[i:i+2]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("packets", "locked", "matrix", "binary", "output"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    parser.add_argument("--incidents", action="store_true")
    parser.add_argument("--live", action="store_true")
    options = parser.parse_args()
    validate(options)
    if options.live:
        asyncio.run(run(options))
