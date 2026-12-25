"""Fail an actual PostgreSQL import commit, then restart the worker and check recovery on all three ledgers."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from verify import COUNT, carried_database, compiled_host, job, ledger, require, serve, sql


from rollback import scalar
from grade_release import DOTNET


def verify(work,archive):
    """Force a deferred assignment failure; prove nothing was committed and that restart completes once."""
    digest = json.loads((archive/"checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host,build):
        if build.returncode:
            raise RuntimeError(build.stdout+build.stderr)
        with carried_database(host,archive/"database.dump",digest) as db:
            return exercise(host, db)


def exercise(host, db, *, runtime=DOTNET, observe_progress=None):
    """Abort a real assignment commit after migration, then retry on restart with the fault removed."""
    sql(db,"""CREATE SEQUENCE public.injected_attempt;
        CREATE FUNCTION abort_import() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN PERFORM nextval('public.injected_attempt'); RAISE EXCEPTION 'injected import commit abort'; END; $$;
        CREATE CONSTRAINT TRIGGER abort_import AFTER INSERT ON picking_assignment
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.location='H') EXECUTE FUNCTION abort_import();""")
    with serve(host, runtime=runtime):
        job(host,"PUT",rate=128)
        deadline = time.monotonic()+10
        while scalar(db,"SELECT is_called FROM public.injected_attempt")!="t":
            if time.monotonic()>deadline:
                raise RuntimeError("Test fault did not fire")
            time.sleep(.05)
    if observe_progress is not None:
        require("no-progress-after-abort", 0, observe_progress())
    require("no-partial-ticket",[0,0,0],ledger(db))
    sql(db,"DROP TRIGGER abort_import ON picking_assignment;")
    with serve(host, runtime=runtime):
        deadline = time.monotonic()+60
        while job(host)["state"] != "Completed":
            if time.monotonic()>deadline:
                require("recovery-deadline", "Completed", job(host)["state"])
            time.sleep(.2)
        require("recovered-once",[COUNT]*3,ledger(db))
        require("recovered-checkpoint",COUNT,job(host)["imported"])
    return dict(injection="deferred assignment commit error", beforeRestart=[0,0,0],
                afterRestart=[COUNT]*3, checkpoint=COUNT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(verify(args.work.resolve(),args.archive),indent=2)+"\n")
