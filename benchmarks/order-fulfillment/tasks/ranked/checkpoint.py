"""Upgrade each frozen session database and carry its cancelled order into ranked picking."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "remainder"))
from grade import balance, carried_database, compiled_host, get, http, serve
from oracle import Ledger, apply
from rollback import sql
from participant import files


def prepare(work, output, arm):
    """Verify the frozen database digest, upgrade it, cancel through HTTP and check restart before export."""
    previous = HERE.parent / "remainder/evidence" / arm / "session"
    digest = json.loads((previous / "checkpoint.json").read_text())["databaseSha256"]
    output.mkdir(parents=True, exist_ok=False)
    source = output / "work"
    shutil.copytree(work, source, ignore=shutil.ignore_patterns("bin", "obj", ".git"))
    dump = output / "database.dump"
    expected = balance(apply(Ledger(), "cancel")[1])
    with compiled_host(source) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, previous / "database.dump", digest, dump) as db:
            sql(db, (HERE / "writer.sql").read_text())
            if arm != "conventional":
                sql(db, (HERE.parent / "remainder/repairs/cohesive.sql").read_text())
            with serve(host):
                if http(host, "cancel-remainder") != (200, expected):
                    raise AssertionError("Carried order cancellation failed")
            with serve(host):
                if get(host, "/orders/legacy/reservation-balance") != (200, expected):
                    raise AssertionError("Restart lost the carried cancellation")
                if get(host, "/inventory/widget")[1]["available"] != 9:
                    raise AssertionError("Restart lost the inventory credit")
    record = dict(arm=arm, inputDatabaseSha256=digest, databaseSha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
                  balance=expected, available=9, source=files(source))
    (output / "checkpoint.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=("conventional","cohesive","cohesive-mcp"))
    args = parser.parse_args()
    prepare(args.work.resolve(), args.output.resolve(), args.arm)
