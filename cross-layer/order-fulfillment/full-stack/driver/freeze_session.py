"""Retain one completed author session and a reproducible source delta against its dispatched inputs."""
import argparse
import difflib
import gzip
import json
from pathlib import Path
import shutil

from participant import files


def freeze(source, session, destination):
    """Reject mismatched starting files or linked outputs; keep database, observations and exact source edits."""
    if files(source) != json.loads((session / "dispatch.json").read_text())["source"]:
        raise ValueError("Cannot freeze a submission against a different authoring input")
    destination.mkdir(parents=True, exist_ok=False)
    for name in ("dispatch.json", "session.json", "checkpoint.json", "grade.json", "database.dump"):
        shutil.copyfile(session / name, destination / name)
    if (session / "planner-transcript.jsonl").exists():
        shutil.copyfile(session / "planner-transcript.jsonl", destination / "planner-transcript.jsonl")
    if (session / "payment-ledger.json").exists():
        shutil.copyfile(session / "payment-ledger.json", destination / "payment-ledger.json")
    if (session / "provider-ledger.json").exists():
        shutil.copyfile(session / "provider-ledger.json", destination / "provider-ledger.json")
    if (session / "search.tar.gz").exists():
        shutil.copyfile(session / "search.tar.gz", destination / "search.tar.gz")
    (destination / "events.jsonl.gz").write_bytes(gzip.compress((session / "events.jsonl").read_bytes(), mtime=0))
    work = session / "work"
    paths = set(files(source))
    for item in work.rglob("*"):
        relative = item.relative_to(work)
        if {"obj", "bin"}.intersection(relative.parts):
            continue
        if item.is_symlink():
            raise ValueError(f"Participant published a linked file: {relative}")
        if item.is_file():
            paths.add(relative.as_posix())
    with (destination / "submission.patch").open("w") as patch:
        for path in sorted(paths):
            left, right = source / path, work / path
            before = left.read_bytes() if left.exists() else b""
            after = right.read_bytes() if right.exists() else b""
            if before != after:
                patch.writelines(difflib.unified_diff(before.decode().splitlines(True), after.decode().splitlines(True),
                    "a/" + path if left.exists() else "/dev/null", "b/" + path if right.exists() else "/dev/null"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "session", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    freeze(args.source, args.session, args.destination)
