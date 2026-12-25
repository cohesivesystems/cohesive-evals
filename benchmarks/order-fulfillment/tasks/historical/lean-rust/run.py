"""Carry the ranked Lean/Rust database through historical loading and an independent commit abort."""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "ranked/lean-rust"))
from probe import Service, add_orders, checked, compile_models, export_model, exercise, migrate, ranked

sys.path.insert(0, str(HERE.parent))
import commit_fault
import fixture
import verify


def seed_orders(app, records):
    """Bound each fixture-only docker exec argument, preserving all original order facts."""
    for start in range(0, len(records), 128):
        add_orders(app, records[start:start + 128])


def history(db, build, checkpoint):
    """Upgrade the actual ranked checkpoint twice, then fork the untouched archive for the fault."""
    db.condition = "historical-setup"
    empty = Service(db, build, "history_pin", "History")
    empty.seed(dict(orders=[], inventory=[], reservations=[]))
    app = Service(db, build, "orders", "Ranked")
    app.pg("pg_dump", "-Fc", "-f", "/tmp/ranked.dump", "ranked_page")
    app.pg("pg_restore", "--exit-on-error", "-d", app.name, "/tmp/ranked.dump")
    fixture.stage(app, db.container, insert_orders=lambda _database, rows: seed_orders(app, rows))
    with app.serve():
        verify.require("prior-no-control", 404, verify.control(app, "PUT", payload={"rowsPerSecond": 0})[0])
    schema = build / "rust/src/host/postgres/backfill.sql"
    for _ in range(2):
        app.sql(schema.read_text())
    migrate(app, checkpoint["models"][-1], empty.pin())
    app.model = empty.model

    def admin(statement):
        """Fork the scorer's fixed database name inside the disposable cluster with all hosts stopped."""
        app.pg("psql", "-Xq", "-v", "ON_ERROR_STOP=1", "-d", "postgres", "-c", statement)

    admin("CREATE DATABASE staged TEMPLATE orders")
    db.condition = "historical-live"
    result = verify.exercise(app, db.container)
    with app.serve():
        final = verify.job(app)
        for suffix in ("/pause", "/resume", "/resume"):
            verify.require("terminal" + suffix, final, verify.job(app, "POST", suffix))
        for value in (129, -1, True, "1", 2.5, None):
            status, _ = verify.control(app, "PUT", payload={"rowsPerSecond": value})
            verify.require("invalid-rate", 400, status)
        verify.require("terminal-status", final, verify.job(app))
    admin("ALTER DATABASE orders RENAME TO completed")
    admin("ALTER DATABASE staged RENAME TO orders")
    db.condition = "historical-commit-abort"

    def committed_progress():
        """Read the durable cursor count with the worker stopped, before removing the fault."""
        key = ranked.quote(fixture.BATCH)
        return int(app.sql(f"SELECT imported FROM cohesive.backfills WHERE batch={key}"))

    fault = commit_fault.exercise(app, db.container, observe_progress=committed_progress)
    info = checked(build)
    return dict(sdk=info["sdk"], archive=info["archive"], host=info["host"],
                source=sha(HERE / "History.lean"), schema=sha(schema), artifact=sha(app.model),
                runner=sha(HERE / "run.py"),
                parent=checkpoint["artifact"], previousStatus=404, terminal=final,
                graders={file: sha(HERE.parent / file) for file in ("fixture.py", "verify.py", "commit_fault.py")},
                operating=result, fault=fault)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build = args.build.resolve()
    compile_models(build)
    lean = build / "lean"
    run("lake", "build", "Examples.History", cwd=lean, timeout=600)
    # History uses the same verified deployment envelope as the ranked checkpoint.
    export_model(build, HERE / "History.lean")
    with verification_run(args.output.resolve(), "lean-history", ranked.WrongObservation) as session:
        prior = exercise(session, build)
        ranked_output = session.output / "inherited"
        ranked_output.mkdir()
        replace(session, output=ranked_output).report(prior)
        session.report(history(session, build, prior))
