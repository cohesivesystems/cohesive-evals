"""Seal and dispatch paired from-scratch verification sessions without any prebuilt probe."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import executable
from scratch_lab import HERE, PARENT, capture, execute, lab, options, packet, sandbox


def schedule():
    """Reuse only the eight pairs previously assigned to executable review."""
    return [slot for slot in executable.schedule() if slot["mode"] == "Run"]


def qualify(args, slot):
    """Build both snapshots as libraries and verify clean scratch capture with no reviewer code."""
    folder = args.root / "qualification" / slot["name"]
    packet(args, slot, folder)
    source = folder / "smoke"
    source.mkdir()
    (source / "verify.sh").write_text("""set -eu
for version in s21 s22; do
    mkdir /tmp/$version
    cp project/* Contract.cs "$version/Search.cs" /tmp/$version/
    dotnet build /tmp/$version/Search.csproj --nologo -v:q
done
echo ready > checks/ready.txt
""")
    with sandbox(folder / "work", args.feed, slot["arm"]) as container:
        result = execute(container, source)
        (folder / "build.log").write_text(result.stdout + result.stderr)
        result.check_returncode()
        capture(container, folder / "saved")
    if (folder / "saved/ready.txt").read_text().strip() != "ready":
        raise ValueError(slot["name"])
    print("qualified", slot["name"], flush=True)
    return dict(name=slot["name"], work=lab.files(folder / "work"), stages=[21, 22])


def manifest(args, prepare=False):
    """Reject changes to historical workspaces, offline feeds, runtime or paired inputs."""
    parent = PARENT / "manifest.json"
    old = read_json(parent)
    controller = lab.controller
    if (old["binary"] != sha(args.binary) or old["model"] != controller.author_session.MODEL
            or old["image"] != lab.SDK or old["postgres"] != lab.POSTGRES
            or old["tokens"] != controller.CALIBRATION.limit or old["seconds"] != controller.author_session.SECONDS):
        raise ValueError("Controller drift")
    for arm, feed in old["feeds"].items():
        if lab.files(args.feed / arm / "feed") != feed:
            raise ValueError(arm)
    controls = read_json(HERE / "controls.json")
    records = []
    for slot in schedule():
        target = args.root / "reading" / slot["name"]
        with TemporaryDirectory() as tmp:
            expected = target if prepare else Path(tmp) / "packet"
            packet(args, slot, expected)
            if lab.files(expected) != lab.files(target) or any(p.is_symlink() for p in target.rglob("*")):
                raise ValueError(slot["name"])
        first = f"Run-{slot['arm']}-{slot['trial']}-1"
        control, = [c for c in controls if c["name"] == first]
        if control["work"] != lab.files(target / "work") or any((target / "work/checks").iterdir()):
            raise ValueError("Scratch directory or input mismatch")
        records.append(dict(slot, files=lab.files(target)))
    sealed = ("protocol.md", "task.md", "postgres.md", "scratch_lab.py", "scratch_study.py",
              "controls.json", "../executable/lab.py", "../executable/executable.py", "../read_layers.py")
    return dict(old, records=records, previous=sha(parent), sealed={p: sha(HERE / p) for p in sealed})


@asynccontextmanager
async def environment(work, binary, model, mcp, **kwargs):
    """Retain the original controller and collect temporary source files before teardown."""
    _, arm, *_ = work.parent.name.split("-")
    kwargs["extra_args"] = options(environment.feed / arm / "feed")
    async with executable.launch(work, binary, model, mcp, **kwargs) as session:
        with lab.database(session[1]) if arm == "Conventional" else nullcontext():
            try:
                yield session
            finally:
                capture(session[1], work.parents[2] / "saved" / work.parent.name)


async def live(args):
    """Keep both arms together and never substitute an interrupted session."""
    args.packets = args.root / "reading"
    args.output = args.root / "reviews"
    args.output.mkdir()
    environment.feed = args.feed
    rows = schedule()
    with patch.object(lab.controller.agent_calibration, "controller", environment):
        for i in range(0, len(rows), 4):
            results = await asyncio.gather(*(lab.controller.review(s, args) for s in rows[i:i+4]),
                                           return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("qualify", "prepare", "validate", "live"))
    for key in ("binary", "previous", "feed", "root", "prior"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    frozen = HERE / "manifest.json"
    if args.action == "qualify":
        with ThreadPoolExecutor(max_workers=2) as pool:
            checks = list(pool.map(lambda s: qualify(args, s), [s for s in schedule() if s["repeat"] == 1]))
        dump(HERE / "controls.json", checks)
    elif args.action == "prepare":
        dump(frozen, manifest(args, True))
    elif manifest(args) != read_json(frozen):
        raise ValueError("Inputs changed")
    elif args.action == "live":
        asyncio.run(live(args))
