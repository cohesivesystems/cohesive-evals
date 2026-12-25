"""Prove the explicit upgrade from a path-sensitive published target while retaining its old rows."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from checkpoint import confirm
from grade import DLL, carried_database, command, compiled_host, serve
from rollback import scalar, sql
from participant import files

HERE = Path(__file__).resolve().parent


def migrate(work, arm, output):
    """Archive only the known old projection, resync twice, compare rows and verify a second cold restore."""
    prior = HERE / "evidence" / arm
    facts = json.loads((prior / "checkpoint.json").read_text())
    output.mkdir(parents=True, exist_ok=False)
    archive = output / "database.dump"
    migration = (HERE / "reference/upgrade-publication.sql").read_text()
    with compiled_host(work, environment={"Shippable__PositionKey": facts["fixturePositionKey"]}) as (host, build):
        build.check_returncode()
        with carried_database(host, prior / archive.name, facts["databaseSha256"], archive, logical=True,
                              exclude_dump_data=facts["excludedDumpData"]) as db:
            # The failed operator transaction rolls back the synthetic incorrect owner on disconnect.
            control = subprocess.run(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders",
                                      "-v", "ON_ERROR_STOP=1"],
                                     input="BEGIN; COMMENT ON TABLE public.order_shippable IS 'unrelated';" + migration,
                                     text=True, capture_output=True)
            if control.returncode == 0 or "Unexpected source projection owner" not in control.stderr:
                raise RuntimeError("Migration did not reject the incorrect projection owner")
            for _ in range(2):
                sql(db, migration)
                command(host, "dotnet", DLL, "--resync-shippable")
                with serve(host):
                    confirm(host)
                rows = "SELECT order_id, quantity FROM public.order_shippable"
                old = rows + "_before_shape_upgrade"
                difference = f"SELECT count(*) FROM (({rows} EXCEPT ALL {old}) UNION ALL ({old} EXCEPT ALL {rows})) changes"
                if scalar(db, difference) != "0":
                    raise RuntimeError("Rebuilt dispatch publication differs from archived rows")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        with carried_database(host, archive, digest, logical=True), serve(host):
            confirm(host)
    facts.update(source=files(work), priorDatabaseSha256=facts["databaseSha256"], databaseSha256=digest,
                 projectionMigration="checked previous owner, retained old table, resynced and compared all rows twice")
    (output / "checkpoint.json").write_text(json.dumps(facts, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=["cohesive", "cohesive-mcp"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    migrate(args.work.resolve(), args.arm, args.output.resolve())
