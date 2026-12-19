"""Verify frozen packets and prepare one isolated author turn, with explicit live opt-in."""
import argparse
import asyncio
from pathlib import Path
import shutil
from types import SimpleNamespace

from freeze import CALIBRATION, MODELS, SDK, author, author_session, controller_hashes, files, schedule
from cohesive_evals.evidence import dump, read_json, sha

MANIFEST = Path(__file__).with_name("manifest.json")


def verify(root):
    """Bind the run to the reviewed schedule, controller settings and exact package bytes."""
    manifest = read_json(MANIFEST)
    if read_json(root / "manifest.json") != manifest or manifest["schedule"] != list(schedule()):
        raise ValueError("Unreviewed pilot manifest")
    if (manifest["controllers"] != controller_hashes() or
            manifest["models"] != MODELS or manifest["image"] != SDK or
            manifest["tokens"] != CALIBRATION.limit or manifest["seconds"] != author_session.SECONDS):
        raise ValueError("Changed pilot settings")
    for arm, expected in manifest["feeds"].items():
        if files(root / arm / "feed") != expected:
            raise ValueError(f"Changed offline feed for {arm}")
    for name, expected in manifest["packets"].items():
        packet = root / name
        if files(packet) != expected:
            raise ValueError(f"Changed packet for {name}")
        if CALIBRATION.prompt((packet / "request.md").read_text()) != (packet / "prompt.md").read_text():
            raise ValueError(f"Changed prompt for {name}")
    return manifest


def prepare(root, runs, entry):
    """Build a fresh workspace. A missing predecessor blocks its chain without a fallback."""
    arm = entry["arm"]
    packet = root / (arm + str(entry["stage"]))
    prior = entry["previous"]
    source = runs / prior / "submission.cs" if prior else packet / "work/Search.cs"
    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= 500_000:
        raise ValueError(f"No usable source for {entry['name']}")
    if prior:
        receipt = read_json(runs / prior / "receipt.json")
        if receipt["name"] != prior or sha(source) != receipt["source"]:
            raise ValueError(f"Changed submission for {prior}")
    folder = runs / entry["name"]
    folder.mkdir(parents=True, exist_ok=False)
    work = folder / "work"
    shutil.copytree(packet / "work", work, ignore=shutil.ignore_patterns("Search.cs"))
    shutil.copyfile(source, work / "Search.cs")
    shutil.copyfile(source, folder / "initial.cs")
    return work, root / arm / "feed", (packet / "request.md").read_text()


async def run(args):
    """Dispatch only the selected turn and seal the source after a recognized controller stop."""
    root = args.root.resolve()
    manifest = verify(root)
    entries = {row["name"]: row for row in manifest["schedule"]}
    entry = entries[args.name]
    if args.live and entry["provider"] == "gpt":
        if not args.binary or sha(args.binary) != manifest["execServer"]:
            raise ValueError("Specify the pinned Linux exec-server for GPT")
        args.binary = args.binary.resolve()
    work, feed, request = prepare(root, args.runs.resolve(), entry)
    if not args.live:
        print("Prepared locally", work)
        return
    turn = SimpleNamespace(**entry, folder=work.parent, binary=args.binary)
    await author.dispatch(turn, work, request, SDK, ["-v", f"{feed}:/feed:ro"],
                          {**files(work), **files(feed)}, "Search.cs")
    dump(turn.folder / "receipt.json", dict(name=entry["name"], initial=sha(turn.folder / "initial.cs"),
                                            source=sha(turn.folder / "submission.cs")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("runs", type=Path)
    parser.add_argument("name", choices=[entry["name"] for entry in schedule()])
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--live", action="store_true", help="Call the selected external model provider")
    asyncio.run(run(parser.parse_args()))
