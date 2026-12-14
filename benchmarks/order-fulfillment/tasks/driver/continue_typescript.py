"""Carry verified TypeScript author snapshots into fresh isolated fulfillment sessions."""
import argparse
import asyncio
import runpy
from functools import partial
import shutil
import subprocess
import sys
from pathlib import Path

from author_typescript import ARMS, CALIBRATION, NODE, POSTGRES_ENV, assess, author, files, prepare, read_json, record, sha
from author_database import carried_database
from grade_release import command, compiled_host, http, serve

FULL = Path(__file__).resolve().parents[1]
RUN = FULL.parent / "campaigns/multi-model-preview-01/gpt-typescript-01"
sys.path.insert(0, str(FULL / "remainder"))
from grade import balance, get, scenario, WrongObservation
from oracle import Ledger, apply
from rollback import sql
sys.path.insert(0, str(FULL / "ranked"))
from qualify import add_rows, exercise as ranked
sys.path.insert(0, str(FULL / "dispatch-view"))
from verify_view import exercise as view
POSITION_KEY = runpy.run_path(str(FULL / "dispatch-view/checkpoint.py"))["POSITION_KEY"]

PARTIAL = dict(id="legacy", status="Packed", held=True, remaining=2, released=1)
CANCELLED = balance(apply(Ledger(), "cancel")[1])


def restore_patch(work, parent):
    """Reject edited starting trees before applying the archived participant patch."""
    dispatch = read_json(parent / "dispatch.json")
    if files(work) != dispatch["source"]:
        raise ValueError("Parent input mismatch")
    patch = parent / "submission.patch"
    if patch.stat().st_size:
        subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)


def ship(host, db):
    """Add the fixture ledger and advance legacy using the participant's own HTTP commands."""
    sql(db, """BEGIN;
        INSERT INTO inventory(sku,available) VALUES ('widget',7);
        INSERT INTO reservations(id,order_id,sku,quantity) VALUES ('res-legacy','legacy','widget',3);
        COMMIT;""")
    with serve(host, runtime=NODE):
        if http(host, "release-quantity", 2)[0] != 200 or http(host, "ship", 1)[0] != 200:
            raise ValueError("Partial shipment failed")
    with serve(host, runtime=NODE):
        details = get(host, "/orders/legacy/details")
        rows = [dict(id="res-legacy", sku="widget", quantity=3, availableStock=7)]
        if http(host) != (200, PARTIAL) or details != (200, dict(id="legacy", status="Packed", reservations=rows)):
            raise ValueError("Restart changed the shipping state or ledger")


def cancel(host, db, *, runtime=NODE):
    """Install warehouse-owned tables and verify cancellation and credit across restart."""
    sql(db, (FULL / "ranked/writer.sql").read_text())
    with serve(host, runtime=runtime):
        if http(host, "cancel-remainder") != (200, CANCELLED):
            raise ValueError("Could not cancel the inherited order")
    with serve(host, runtime=runtime):
        if get(host, "/orders/legacy/reservation-balance") != (200, CANCELLED):
            raise ValueError("Cancellation lost at restart")
        if get(host, "/inventory/widget")[1]["available"] != 9:
            raise ValueError("Stock credit lost at restart")


def checkpoint(arm, task, output):
    """Rebuild the parent and export its evolved data without altering the archived session."""
    roots, image = prepare(arm, output)
    work = roots / arm
    parent = RUN / arm
    restore_patch(work, parent)
    if task == "ranked":
        parent = RUN / "remainder" / arm
        restore_patch(work, parent)
    source = output / "trees" / arm / "work"
    source.parent.mkdir(parents=True)
    work.rename(source)
    stage = output / "stage"
    folder = stage / "evidence" / arm
    folder.mkdir(parents=True)
    packet = (FULL / task / "task.md").read_text()
    patch = parent / "submission.patch"
    options = {}
    if task == "dispatch-view":
        parent = RUN / "remainder" / arm / "input"
        options = dict(logicalReplication=True, fixturePositionKey=POSITION_KEY)
        packet = packet.replace("dotnet <application.dll>", "node dist/server.js")
    (stage / "task.md").write_text(packet)
    previous = read_json(parent / "checkpoint.json")["databaseSha256"]
    dump = folder / "database.dump"
    with compiled_host(source, runtime=NODE, environment=POSTGRES_ENV, image=image) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", previous, dump, logical=bool(options)) as db:
            command(host, *NODE.program, "--migrate")
            if task == "remainder":
                ship(host, db)
            elif task == "ranked":
                cancel(host, db)
            else:
                sql(db, "INSERT INTO orders(id,status,remaining) VALUES ('control','Packed',4)")
                with serve(host, runtime=NODE):
                    expected = dict(id="control", status="Packed", held=False, remaining=4, released=0)
                    if http(host) != (200, PARTIAL) or http(host, key="control") != (200, expected):
                        raise ValueError("Dispatch branch changed the inherited orders")
    record(folder / "checkpoint.json", dict(task=task, source=files(source), databaseSha256=sha(dump),
           priorDatabaseSha256=previous, parentPatchSha256=sha(patch), **options))
    return stage, image


def insert_orders(db, orders):
    """Append the evaluator's picking cohort without invoking the fresh-database seed command."""
    rows = [(row["id"], row["status"], row["remaining"]) for row in orders]
    sql(db, add_rows("orders(id,status,remaining)", rows))


def grade_task(work, image, *, task, folder, tests, runtime=NODE, arm="conventional"):
    """Run each schedule on a fresh pre-author restore and record test results independently."""
    checkpoint = read_json(folder / "checkpoint.json")
    env = dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    if task == "dispatch-view":
        env["Shippable__PositionKey"] = checkpoint["fixturePositionKey"]
    with compiled_host(work, image=image, runtime=runtime, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        schedules = ("cancel-first", "ship-first", "race", "race", "race") if task == "remainder" else (task,)
        records = []
        for seed, variant in enumerate(schedules, 1071):
            with carried_database(host, folder / "database.dump", checkpoint["databaseSha256"],
                                  logical=task == "dispatch-view") as db:
                if tests:
                    test_args = (["npm", "test"] if runtime == NODE else
                                 ["dotnet", "run", "--project", "tests/Fulfillment.Tests"])
                    result = command(host, *test_args, check=False, timeout=120)
                    return dict(kind="passed" if not result.returncode else "failed", exitCode=result.returncode,
                                output=(result.stdout + result.stderr)[-4000:])
                for _ in range(2):
                    migration = command(host, *runtime.program, "--migrate", check=False)
                    if migration.returncode:
                        return dict(kind="migration", detail=(migration.stdout + migration.stderr)[-2400:])
                try:
                    if task == "ranked":
                        return ranked(host, db, runtime=runtime, insert_orders=insert_orders if runtime == NODE else None)
                    if task == "dispatch-view":
                        return view(host, db, arm, runtime=runtime)
                    records.append(scenario(host, variant, seed, runtime=runtime))
                except WrongObservation as error:
                    return dict(**error.result, scenario=variant, prior=records)
                except RuntimeError as error:
                    if str(error).startswith("Host readiness failed"):
                        return dict(kind="startup", detail=str(error))
                    raise
        return dict(kind="passed", scenarios=records)


def main():
    """Dispatch one task on a fresh copy of a previously frozen arm."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=["remainder", "ranked", "dispatch-view"])
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--grade-to", type=Path, help="Freeze and grade an existing session")
    args = parser.parse_args()
    output = args.output.resolve()
    if args.grade_to:
        if sha(args.binary) != read_json(output / "session/dispatch.json")["execServerSha256"]:
            raise ValueError("Exec server differs from dispatch")
        stage = output / "stage"
        folder = stage / "evidence" / args.arm
        if (stage / "task.md").read_text() != (FULL / args.task / "task.md").read_text().replace(
                "dotnet <application.dll>", "node dist/server.js"):
            raise ValueError("Wrong task for staged input")
        grader = partial(grade_task, task=args.task, folder=folder)
        assess(args.arm, output, args.grade_to.resolve(), stage=stage, grader=grader)
        shutil.copytree(folder, args.grade_to.resolve() / "input")
        return
    stage, image = checkpoint(args.arm, args.task, output)
    asyncio.run(author(args.arm, output / "trees", args.binary.resolve(), output / "session",
                       None, None, stage=stage, policy=CALIBRATION, node_image=image))


if __name__ == "__main__":
    main()
