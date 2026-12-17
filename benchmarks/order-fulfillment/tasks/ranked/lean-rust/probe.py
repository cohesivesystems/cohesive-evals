"""Replay the published ranked schedules from the actual cancellation checkpoint."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import sha, read_json
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "remainder/lean-rust"
sys.path.insert(0, str(PREVIOUS))
from adapter import Service
from prepare import HOST
from build import checked
from qualify import release_paths
import grade as remainder

sys.path[:0] = [str(HERE.parent), str(HERE.parents[1])]
from ranked import qualify as ranked


def compile_models(build):
    """Compile the original application and its extension against the same Lean libraries."""
    lean = build / "lean"
    checked(build)
    shutil.copyfile(PREVIOUS / "Shipping.lean", lean / "Examples/Shipping.lean")
    run("lake", "build", "Examples.Shipping", "Examples.Picking", cwd=lean, timeout=600,
        stdout=sys.stderr)
    export_model(build, HERE / "Ranked.lean")


def export_model(build, entry):
    """Frame the exact bytes emitted by a verified deployment entry point."""
    raw = capture("lake", "env", "lean", "-DwarningAsError=true", entry, cwd=build / "lean")
    digest = hashlib.sha256(raw.encode()).hexdigest()
    (build / entry.with_suffix(".cohesive").name).write_text('{"sha256":"' + digest + '","model":' + raw + '}')


def add_orders(service, rows):
    """Insert only the evaluator's additional packed orders, retaining the original ledger."""
    records = [dict(row, held=False, released=0, cancelledQuantity=0, partition="local")
               for row in rows]
    service.sql(f"""INSERT INTO cohesive.entities(root,key,route,body)
        SELECT 'example/order', body->>'id', ARRAY['local'], body
        FROM jsonb_array_elements({ranked.quote(json.dumps(records, ensure_ascii=False))}::jsonb) body""")


def packed(service, orders):
    """Adapt the supplemental grader's smaller packed cohort."""
    add_orders(service, [dict(id=k, status=o.status, remaining=o.remaining) for k, o in orders.items()])


def migrate(app, prior, target):
    """Change the exact deployment pin offline. Keep entity data and receipts untouched."""
    ledger = """
        SELECT to_jsonb(e) FROM cohesive.entities e ORDER BY ordinal;
        SELECT to_jsonb(r) FROM cohesive.receipts r ORDER BY instance,step;
        SELECT to_jsonb(i) FROM cohesive.invocations i ORDER BY instance
    """
    before = app.sql(ledger)
    script = f"""BEGIN;
        SET LOCAL lock_timeout = '5s';
        LOCK TABLE cohesive.deployment, cohesive.entities, cohesive.invocations, cohesive.receipts
            IN ACCESS EXCLUSIVE MODE;
        DO $upgrade$
        BEGIN
          IF EXISTS (SELECT FROM cohesive.invocations WHERE outcome IS NULL) THEN
            RAISE EXCEPTION 'ranked.pendingWork';
          END IF;
          UPDATE cohesive.deployment SET pin = {ranked.quote(json.dumps(target))}::jsonb
          WHERE pin = {ranked.quote(json.dumps(prior))}::jsonb;
          IF NOT FOUND AND NOT EXISTS (
              SELECT FROM cohesive.deployment WHERE pin = {ranked.quote(json.dumps(target))}::jsonb
          ) THEN
              RAISE EXCEPTION 'ranked.unexpectedDeployment';
          END IF;
        END $upgrade$;
        COMMIT;"""
    for _ in range(2):
        app.sql(script)
        if app.pin() != target or app.sql(ledger) != before:
            raise ValueError("ranked migration changed the ledger or failed to install the expected pin")


def exercise(db, build):
    """Restore the frozen partial shipment, cancel via HTTP, then upgrade each copy."""
    archive = PREVIOUS / "evidence/database.dump"
    checkpoint = read_json(PREVIOUS / "evidence/report.json")["conditions"]["checkpoint"]
    if sha(archive) != checkpoint["databaseSha256"]:
        raise ValueError("checkpoint drift")
    run("docker", "cp", archive, f"{db.container}:/tmp/partial.dump")
    pins = []
    for model in ("Candidate", "Ranked"):
        empty = Service(db, build, model.lower(), model)
        empty.seed(dict(orders=[], inventory=[], reservations=[]))
        pins.append(empty.pin())

    def install(app):
        """Provision the public writer schema on each isolated copy before switching models."""
        app.sql((HERE.parent / "writer.sql").read_text())
        migrate(app, *pins)

    parent = Service(db, build, "previous")
    parent.pg("pg_restore", "--exit-on-error", "-d", parent.name, "/tmp/partial.dump")
    parent.sql((PREVIOUS / "upgrade.sql").read_text())
    with parent.serve():
        status, _ = parent.http("cancel-remainder")
        if status != 200 or parent.get("/locations/A/pick-list")[0] != 404:
            raise ValueError("unexpected cancellation checkpoint or negative control")
    parent.pg("pg_dump", "-Fc", "-f", "/tmp/cancelled.dump", parent.name)
    results = {}
    for name, scenario, extra in [
        ("ranked_page", ranked.exercise, dict(insert_orders=add_orders)),
        ("exclusions", ranked.exclusions, dict(seed=packed)),
    ]:
        db.condition = name
        app = Service(db, build, name, "Ranked")
        app.pg("pg_restore", "--exit-on-error", "-d", name, "/tmp/cancelled.dump")
        install(app)
        results[name] = scenario(app, app, transport=Service, **extra)
    retained = []
    for number, variant in remainder.SCHEDULES:
        db.condition = f"retained_{number}"
        app = Service(db, build, db.condition, "Ranked")
        app.pg("pg_restore", "--exit-on-error", "-d", app.name, "/tmp/partial.dump")
        app.sql((PREVIOUS / "upgrade.sql").read_text())
        install(app)
        record = remainder.scenario(app, variant, number, serve=Service.serve,
                                    http=Service.http, get=Service.get)
        retained.append(record)
    db.condition = "inherited_paths"
    lifecycle = release_paths(db, build, model="Ranked", after_upgrade=install)
    info = checked(build)
    return dict(results, lifecycle=lifecycle, negativeStatus=404, source=sha(HERE / "Ranked.lean"),
                input=sha(archive), host=sha(build / HOST), models=pins, sdk=info["sdk"],
                archive=info["archive"], artifact=sha(build / "Ranked.cohesive"),
                writer=sha(HERE.parent / "writer.sql"), retained=retained)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compile_models(args.build.resolve())
    with verification_run(args.output.resolve(), "lean-ranked", ranked.WrongObservation) as session:
        session.report(exercise(session, args.build.resolve()))
