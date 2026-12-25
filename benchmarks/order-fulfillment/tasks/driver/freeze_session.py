"""Retain one completed author session and a reproducible source delta against its dispatched inputs."""
import argparse
import difflib
import gzip
import json
from pathlib import Path
import shutil

from participant import files


def freeze(source, session, destination, *, context_lines=3, source_only=False):
    """Check the source and retain its edits. Explicit source-only recovery allows a missing final snapshot."""
    if files(source) != json.loads((session / "dispatch.json").read_text())["source"]:
        raise ValueError("Cannot freeze a submission against a different authoring input")
    destination.mkdir(parents=True, exist_ok=False)
    required = ("dispatch.json", "session.json")
    if not source_only:
        required += ("checkpoint.json", "grade.json", "database.dump")
    for name in required:
        shutil.copyfile(session / name, destination / name)
    for name in ("forecast-ledger.json", "planner-transcript.jsonl", "payment-ledger.json", "movements.json",
                 "provider-ledger.json", "search.tar.gz", "cosmos.json.gz", "broker-records.json"):
        if (session / name).exists():
            shutil.copyfile(session / name, destination / name)
    (destination / "events.jsonl.gz").write_bytes(gzip.compress((session / "events.jsonl").read_bytes(), mtime=0))
    work = session / "work"
    paths = set(files(source))
    for item in work.rglob("*"):
        relative = item.relative_to(work)
        if {"obj", "bin", "__pycache__"}.intersection(relative.parts):
            continue
        if item.is_symlink():
            raise ValueError(f"Participant published a linked file: {relative}")
        if item.is_file():
            paths.add(relative.as_posix())
    with (destination / "submission.patch").open("w") as patch:
        empty_changes = []
        for path in sorted(paths):
            left, right = source / path, work / path
            before = left.read_bytes() if left.exists() else b""
            after = right.read_bytes() if right.exists() else b""
            # difflib cannot distinguish an absent file from an empty one.
            if not before and not after and left.exists() != right.exists():
                action = "new" if right.exists() else "deleted"
                empty_changes.append((path, action))
            if before != after:
                lines = difflib.unified_diff(
                    before.decode().splitlines(True), after.decode().splitlines(True),
                    "a/" + path if left.exists() else "/dev/null",
                    "b/" + path if right.exists() else "/dev/null",
                    n=context_lines,
                )
                for line in lines:
                    patch.write(line)
                    # difflib preserves missing line endings but omits Git's required marker.
                    if not line.endswith("\n"):
                        patch.write("\n\\ No newline at end of file\n")
        # Append Git mode headers after all standalone unified hunks.
        for path, action in empty_changes:
            old = json.dumps("a/" + path, ensure_ascii=False)
            new = json.dumps("b/" + path, ensure_ascii=False)
            patch.write(f"diff --git {old} {new}\n{action} file mode 100644\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "session", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    freeze(args.source, args.session, args.destination)
