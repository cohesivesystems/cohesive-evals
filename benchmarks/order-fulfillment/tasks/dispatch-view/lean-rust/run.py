"""Grade a carried Lean/Rust order using the existing dispatch-view schedule and independent oracle."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from build_dispatch import HERE, MODES, PREVIOUS, SDK
from adapter import Service, validate
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

sys.path.insert(0, str(HERE.parent))
from verify_view import WrongObservation, equal, exercise


def write_order(app, state, rollback):
    """Change exactly the evaluator's legacy order through an independent PostgreSQL connection."""
    status, held, remaining, released = state
    fields = dict(status=status, held=held, remaining=remaining, released=released)
    payload = json.dumps(fields).replace("'", "''")
    end = "ROLLBACK" if rollback else "COMMIT"
    changed = app.sql(f"""BEGIN;
        UPDATE cohesive.entities SET body=body || '{payload}'::jsonb, version=version+1
        WHERE root='example/order' AND route=ARRAY['local'] AND key='legacy'
        RETURNING key;
        {end};""")
    if changed != "legacy":
        raise ValueError("External writer missed the carried order")


def resync(app):
    """Return the setup-only generic operator command's exit code to the shared grader."""
    result = subprocess.run([app.binary, "resync", app.model], timeout=30,
                            env=dict(app.env, COHESIVE_SETUP="1"))
    return result.returncode


def qualify(db, build, info, mode):
    """Restore the pre-cancellation parent and verify the new view against unchanged observations."""
    db.condition = "dispatch"
    archive = PREVIOUS / "evidence/database.dump"
    checkpoint = read_json(PREVIOUS / "evidence/report.json")["conditions"]["checkpoint"]
    if sha(archive) != checkpoint["databaseSha256"]:
        raise ValueError("Partial-release archive changed")
    run("docker", "cp", archive, f"{db.container}:/tmp/partial.dump")
    app = Service(db, build, "orders", "Parent")
    app.pg("pg_restore", "--exit-on-error", "-d", app.name, "/tmp/partial.dump")
    # Same independent control as dispatch-view/checkpoint.py. Keep all carried records.
    app.sql("""INSERT INTO cohesive.entities(root,route,key,body)
        VALUES ('example/order', ARRAY['local'], 'control',
        '{"id":"control","partition":"local","status":"Packed","held":false,"remaining":4,"released":0}')""")
    with app.serve():
        equal("pre-upgrade", (200, checkpoint["shipping"]), app.http())
        equal("parent-has-no-view", 404, app.get("/orders/legacy/shippable")[0])
    ledger = """SELECT to_jsonb(e) FROM cohesive.entities e ORDER BY ordinal;
        SELECT to_jsonb(r) FROM cohesive.receipts r ORDER BY instance,step;
        SELECT to_jsonb(i) FROM cohesive.invocations i ORDER BY instance"""
    before = app.sql(ledger)
    app.model = build / f"{mode}.cohesive"
    equal("install", 0, resync(app))
    equal("source-ledger", before, app.sql(ledger))
    result = exercise(app, db.container, "lean-rust", serve=Service.serve, get=Service.get,
                      http=Service.http, write_order=write_order, resync=resync)
    return dict(sdk=SDK, archive=info["archive"], host=info["host"], source=info["dispatch"],
                entry=info["entries"][mode], maintenance=MODES[mode],
                parent=info["models"]["Parent"], artifact=info["models"][mode],
                checkpoint=sha(archive), grader=sha(HERE.parent / "verify_view.py"),
                runner=sha(Path(__file__)), parentStatus=404, ledgerPreserved=True, observations=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=MODES, default="Transactional")
    args = parser.parse_args()
    build = args.build.resolve()
    info = validate(build, SDK)
    mode = args.mode
    if (info["dispatch"] != sha(HERE / "Dispatch.lean")
            or info["entries"][mode] != sha(HERE / f"{mode}.lean")
            or info["models"][mode] != sha(build / f"{mode}.cohesive")):
        raise ValueError("Dispatch model changed")
    with verification_run(args.output.resolve(), "lean-dispatch", WrongObservation) as session:
        session.report(qualify(session, build, info, mode))
