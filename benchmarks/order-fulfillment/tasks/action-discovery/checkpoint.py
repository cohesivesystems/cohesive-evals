"""Capture the qualified source and both published dispatch rows, then exercise a cold restore."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "remainder"))
from grade import carried_database, compiled_host, get, http, serve
from participant import files


def confirm(host):
    """Require matching shipping and publication on the first successful reads after startup."""
    for key, remaining, held, released, quantity in [
        ("legacy", 2, True, 1, 1), ("control", 4, False, 0, 4)
    ]:
        expected = dict(id=key, status="Packed", remaining=remaining, held=held, released=released)
        if http(host, key=key) != (200, expected):
            raise RuntimeError(f"Unexpected carried order {key}")
        if get(host, f"/orders/{key}/shippable") != (200, dict(orderId=key, quantity=quantity)):
            raise RuntimeError(f"Unexpected carried publication for {key}")


def prepare(work, arm, output):
    """Build the qualified app, archive its populated database and admit the archive only after restore."""
    previous = HERE.parent / "dispatch-view" / "evidence" / arm
    facts = json.loads((previous / "checkpoint.json").read_text())
    output.mkdir(parents=True, exist_ok=False)
    source = output / "work"
    shutil.copytree(work, source)
    archive = output / "database.dump"
    # Logical backups preserve published rows but cannot transfer a replication slot or its WAL.
    # This isolated warehouse has one projection. Rebootstrap its provider progress on restore.
    excluded = () if arm == "conventional" else ("cohesive.materialization_state_ledgers",)
    environment = {"Shippable__PositionKey": facts["fixturePositionKey"]}
    with compiled_host(source, environment=environment) as (host, build):
        build.check_returncode()
        with carried_database(host, previous / archive.name, facts["databaseSha256"], archive, logical=True,
                              exclude_dump_data=excluded):
            with serve(host):
                confirm(host)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        with carried_database(host, archive, digest, logical=True), serve(host):
            confirm(host)
    facts.update(excludedDumpData=excluded, source=files(source), priorDatabaseSha256=facts["databaseSha256"], databaseSha256=digest)
    (output / "checkpoint.json").write_text(json.dumps(facts, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=["conventional", "cohesive", "cohesive-mcp"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.work.resolve(), args.arm, args.output.resolve())
