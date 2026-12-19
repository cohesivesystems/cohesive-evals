"""Run the sealed review schedule once, using the existing isolated read-only GPT controller."""
import argparse
import asyncio
import json
from pathlib import Path

import agent_calibration
import author_session
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from collect import counters
from study import HERE, plan, prompt
from turn import files, SDK


def verify(packets, binary):
    """Reject changes to the schedule, questions, scoring rules, controller or exposed file set."""
    manifest = read_json(packets / "manifest.json")
    if (manifest["schedule"] != list(plan()) or sha(binary) != manifest["binary"]
            or manifest["tokens"] != CALIBRATION.limit or manifest["seconds"] != author_session.SECONDS
            or manifest["model"] != author_session.MODEL or manifest["image"] != SDK):
        raise ValueError("Study settings changed")
    for filename, digest in manifest["sealed"].items():
        if sha(HERE / filename) != digest:
            raise ValueError(filename)
    for slot in plan():
        packet = packets / slot["name"]
        allowed = {"Search.cs", "Contract.cs", "SchemaChanges.cs"}
        if slot["arm"] == "Cohesive":
            allowed.add("SDK.md")
        work = packet / "work"
        contents = files(work)
        if (set(contents) != allowed or any(p.is_symlink() for p in work.rglob("*"))
                or (packet / "prompt.md").read_text() != CALIBRATION.prompt(prompt(slot["stage"]))
                or dict(files=contents, prompt=sha(packet / "prompt.md")) != manifest["packets"][slot["name"]]):
            raise ValueError(slot["name"])


async def review(slot, args):
    """Use one ephemeral context, no external tools, and expose only the packet as a read-only mount."""
    packet = args.packets / slot["name"]
    target = args.output / slot["name"]
    target.mkdir()
    question = (packet / "prompt.md").read_text()
    async with agent_calibration.controller(packet / "work", args.binary, author_session.MODEL,
                                            None, writable=False, image=SDK) as (app, _, thread, env, _):
        start = asyncio.get_running_loop().time()
        turn = await agent_calibration.rpc(app, 5, "turn/start", dict(
            threadId=thread, environments=env, sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
            input=[dict(type="text", text=question, text_elements=[])]))
        session = await author_session.observe(app, thread, turn["turn"]["id"], target, start, CALIBRATION)
    dump(target / "session.json", session)
    if session["stop"] not in ("completed", "token-budget", "wall-budget"):
        raise RuntimeError(f"Interrupted {slot['name']}")
    print("sealed", slot["name"], flush=True)


def collect(packets, output):
    """Reconcile usage and grade final answers only after all attempts are sealed."""
    from score import score

    rows = []
    for slot in plan():
        folder = output / slot["name"]
        session = read_json(folder / "session.json")
        usage = counters(folder, session)
        answers = []
        for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
            if event["method"] != "item/completed":
                continue
            item = event["params"]["item"]
            if item["type"] == "agentMessage" and item.get("phase") == "final_answer":
                answers.append(item["text"])
        result = dict(kind=session["stop"])
        if session["stop"] == "completed":
            result = score(slot["stage"], answers[0] if len(answers) == 1 else "")
        rows.append(dict(**slot, seconds=session["elapsedSeconds"], **usage, grade=result))
    dump(output / "results.json", dict(manifest=sha(packets / "manifest.json"), runs=rows))


async def run(args):
    """Bound concurrency without retrying interrupted or malformed attempts."""
    verify(args.packets, args.binary)
    args.output.mkdir()
    schedule = list(plan())
    for start in range(0, len(schedule), 4):
        results = await asyncio.gather(*(review(slot, args) for slot in schedule[start:start+4]),
                                       return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result
    verify(args.packets, args.binary)
    collect(args.packets, args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("packets", "binary", "output"):
        parser.add_argument(key, type=lambda name: Path(name).resolve())
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        asyncio.run(run(args))
    else:
        verify(args.packets, args.binary)
