"""Carry each frozen ranked session database through its qualified rank implementation into historical load."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ranked"))
from qualify import carried_database, compiled_host, exercise, sql
from participant import files
from fixture import BATCH, COUNT, stage


def prepare(work, arm, output):
    """Restore the final session, apply its disclosed repair, and export the verified 120-order working set."""
    previous = HERE.parent/"ranked/evidence"/arm/"session"
    digest = json.loads((previous/"checkpoint.json").read_text())["databaseSha256"]
    output.mkdir(parents=True,exist_ok=False)
    source = output/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    if arm != "conventional":
        subprocess.run(["git","apply","--no-index",str(HERE/"export-query.patch")],cwd=source,check=True)
    dump = output/"database.dump"
    with compiled_host(source) as (host,build):
        if build.returncode:
            raise RuntimeError(build.stdout+build.stderr)
        with carried_database(host,previous/"database.dump",digest,dump) as db:
            if arm != "conventional":
                sql(db,(HERE.parent/"ranked/repairs/read-model.sql").read_text())
            result = exercise(host,db)
            stage(host,db)
            if result["kind"] != "passed":
                raise AssertionError(result)
    record = dict(arm=arm,inputDatabaseSha256=digest,databaseSha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
                  ranked=result,source=files(source))
    (output/"checkpoint.json").write_text(json.dumps(record,indent=2)+"\n")


def prepare_transfer(root, arm, output):
    """Replay a qualified Alchemy parent and cold-check its staged input without grading an importer."""
    from author_database import POSTGRES_ENV
    from grade_release import command, serve
    from qualify import expect_page, get
    from rollback import scalar
    from transfer import MATCHED, NODE, continuation, digest, read_json, record, sha

    previous = root / "qualification" / arm / "ranked"
    checkpoint = read_json(previous / "checkpoint.json")
    image = read_json(MATCHED)["images"][arm]
    if read_json(previous.parent / "starter.json")["image"] != image:
        raise ValueError("Use the frozen transfer image for the ranked handoff")
    if read_json(previous / "grade.json")["kind"] != "passed":
        raise ValueError("Ranked parent did not qualify")
    output.mkdir(parents=True, exist_ok=False)
    source = output / "work"
    shutil.copytree(previous / "work", source)
    if digest(source) != checkpoint["source"]:
        raise ValueError("Ranked source drift")
    dump = output / "database.dump"
    prior = checkpoint["databaseSha256"]
    with compiled_host(source, image=image, runtime=NODE, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        with carried_database(host, previous / "database.dump", prior, dump) as db:
            command(host, *NODE.program, "--migrate")
            ranked = exercise(host, db, runtime=NODE, insert_orders=continuation.insert_orders)
            if ranked["kind"] != "passed":
                raise AssertionError(ranked)
            stage(host, db, insert_orders=continuation.insert_orders)

    # A fresh host and a restored archive are the boundary the next maintainer receives.
    archive = sha(dump)
    with compiled_host(source, image=image, runtime=NODE, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        with carried_database(host, dump, archive) as db:
            command(host, *NODE.program, "--migrate")
            joined = scalar(db, f"""SELECT count(*) FROM picking_history h JOIN orders o ON o.id=h.order_id
                WHERE h.batch_id='{BATCH}' AND o.remaining=1""")
            if int(joined) != COUNT:
                raise ValueError(f"Expected {COUNT} staged tickets with orders, found {joined}")
            with serve(host, runtime=NODE):
                page = [dict(orderId="P018", priority=100)] + [dict(orderId=f"P{i:03}", priority=0) for i in range(16)]
                expect_page(host, "B", "restored-live-page", page)
                expect_page(host, "H", "before-import", [])
                if get(host, "/orders/legacy/reservation-balance") != (200, continuation.CANCELLED):
                    raise ValueError("Restored cancellation mismatch")
                if get(host, "/inventory/widget")[1]["available"] != 9:
                    raise ValueError("Restored stock mismatch")
    record(output / "checkpoint.json", dict(arm=arm, inputDatabaseSha256=prior, databaseSha256=archive,
           source=files(source), ranked=ranked, staged=COUNT, coldRestore=True, image=image))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="Ranked workspace, or transfer qualification root for Alchemy")
    parser.add_argument("arm",choices=("conventional", "cohesive", "cohesive-mcp", "alchemy", "alchemy-native"))
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    runner = prepare_transfer if args.arm in ("alchemy", "alchemy-native") else prepare
    runner(args.work.resolve(), args.arm, args.output.resolve())
