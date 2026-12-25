"""Run independent matched read-only and executable reviews with sealed dual-version packets."""
import argparse
import asyncio
from contextlib import asynccontextmanager, nullcontext
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from lab import BASE, HERE, POSTGRES, SCHEMA, SDK, controller, database, files, mounts, packet
import read_layers

launch = controller.agent_calibration.controller


def schedule():
    """Preserve stage 22 trial order, shuffling conditions within independent blocks."""
    rows = read_json(BASE / "reading.json")["records"]
    rng = Random(2202)
    for block in range(8):
        pair = rows[2*block:2*block+2]
        if len({(r["trial"], r["repeat"]) for r in pair}) != 1:
            raise ValueError(block)
        group = []
        for old in pair:
            for mode in ("Read", "Run"):
                group.append(dict(arm=old["arm"], trial=old["trial"], repeat=old["repeat"],
                                  mode=mode, block=block+1, name=mode + "-" + old["name"]))
        rng.shuffle(group)
        yield from group


def manifest(args, prepare=False):
    """Bind each packet to verified snapshots, previously locked dependencies and controller."""
    parent = BASE / "manifest.json"
    old = read_json(parent)
    if (sha(args.binary) != old["binary"] or controller.author_session.MODEL != old["model"]
            or controller.CALIBRATION.limit != old["tokens"] or controller.author_session.SECONDS != old["seconds"]
            or SDK != old["image"] or read_layers.oracle() != read_json(BASE / "reading.json")["answers"]):
        raise ValueError("Controller or key changed")
    for arm, feed in old["feeds"].items():
        if files(args.feed / arm / "feed") != feed:
            raise ValueError(arm)
    checks = read_json(HERE / "checks.json")
    if len(checks) != 8 or checks != read_json(args.root / "checks-1234.json"):
        raise ValueError("Qualification drift")
    records = []
    for slot in schedule():
        name = slot["name"]
        arm, trial = slot["arm"], slot["trial"]
        target = args.root / "reading" / name
        with TemporaryDirectory() as folder:
            expected = target if prepare else Path(folder) / name
            packet(args.previous, expected / "work", arm, trial, slot["mode"] == "Run")
            hashes = files(target)
            if hashes != files(expected) or any(p.is_symlink() for p in target.rglob("*")):
                raise ValueError(name)
        control, = [c for c in checks if (c["arm"], c["trial"]) == (arm, trial)]
        if control["passed"] != 56 or control["sources"] != [hashes[f"work/s{s}/Search.cs"] for s in (21, 22)]:
            raise ValueError(name)
        if slot["mode"] == "Run" and files(args.root / "qualification" / f"{arm}-{trial}" / "work") != files(target / "work"):
            raise ValueError("Unqualified harness")
        records.append(dict(slot, files=hashes))
    sealed = ("lab.py", "executable.py", "protocol.md", "qualify.py", "checks.json", "run.sh", "execute.md",
              "Lab.cs.txt", "Probe.cs.txt", "Cohesive.cs.txt", "Conventional.cs.txt", "../read_layers.py",
              "../questions.md", "../requirement.md", "../reading.json")
    return dict(records=records, previous=sha(parent), schema=sha(SCHEMA), postgres=POSTGRES,
                sealed={p: sha(HERE / p) for p in sealed},
                **{k: old[k] for k in ("binary", "image", "model", "tokens", "seconds", "feeds", "sdk")})


@asynccontextmanager
async def environment(work, binary, model, mcp, **options):
    """Add an offline feed for executable slots and a loopback database for conventional execution."""
    mode, arm, *_ = work.parent.name.split("-")
    if mode == "Run":
        options["extra_args"] = mounts(environment.feed / arm / "feed")
    async with launch(work, binary, model, mcp, **options) as session:
        service = database(session[1]) if mode == "Run" and arm == "Conventional" else nullcontext()
        with service:
            yield session


async def live(args):
    """Use the original single-turn reader in groups of four, never replacing an attempt."""
    args.packets = args.root / "reading"
    args.output = args.root / "reviews"
    args.output.mkdir()
    rows = list(schedule())
    environment.feed = args.feed
    with patch.object(controller.agent_calibration, "controller", environment):
        for index in range(0, len(rows), 4):
            results = await asyncio.gather(*(controller.review(r, args) for r in rows[index:index+4]),
                                           return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "live", "validate"))
    for key in ("binary", "previous", "feed", "root"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    path = HERE / "manifest.json"
    if args.action == "prepare":
        dump(path, manifest(args, True))
    elif manifest(args) != read_json(path):
        raise ValueError("Changed experiment")
    elif args.action == "live":
        asyncio.run(live(args))
