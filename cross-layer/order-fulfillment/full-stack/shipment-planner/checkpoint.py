"""Admit a discovery-qualified host and warehouse only after both product transports return matching offers."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "action-discovery"))
from verify import mcp
from grade import carried_database, compiled_host, get, serve
from participant import files


def prepare(work, archive, arm, root):
    """Pin the exact clean participant source, restored warehouse and position key for one planner session."""
    previous = json.loads((archive / "checkpoint.json").read_text())
    start = root / arm
    start.mkdir(parents=True, exist_ok=False)
    source = start / "work"
    shutil.copytree(work, source, ignore=shutil.ignore_patterns("bin", "obj"))
    evidence = HERE / "evidence" / arm
    evidence.mkdir(parents=True, exist_ok=False)
    dump = evidence / "database.dump"
    shutil.copyfile(archive / dump.name, dump)
    digest = hashlib.sha256(dump.read_bytes()).hexdigest()
    if digest != previous["databaseSha256"]:
        raise ValueError("Carried warehouse differs from its qualified checkpoint")
    with compiled_host(source, environment={"Shippable__PositionKey": previous["fixturePositionKey"]}) as (host, build):
        build.check_returncode()
        with carried_database(host, dump, digest, logical=True), serve(host):
            for order, limit in (("legacy", 1), ("control", 4)):
                status, http = get(host, f"/orders/{order}/actions")
                if status != 200 or mcp(host, order) != dict(error=False, body=http):
                    raise RuntimeError("Product transports disagree on the carried order")
                if next(a["maxQuantity"] for a in http["actions"] if a["name"] == "ship") != limit:
                    raise RuntimeError("Incorrect inherited shipping authorization")
    previous.update(source=files(source), productPlanner=True)
    (evidence / "checkpoint.json").write_text(json.dumps(previous, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "root"):
        parser.add_argument(name, type=Path)
    parser.add_argument("arm")
    args = parser.parse_args()
    prepare(args.work.resolve(), args.archive.resolve(), args.arm, args.root.resolve())
