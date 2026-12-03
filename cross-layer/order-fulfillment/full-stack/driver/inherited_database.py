"""Freeze pre-upgrade PostgreSQL data, then restore and read it independently for each arm."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from checkpoint_pair import HOST_DLL, Mismatch, capture, expect, run, serve, shipping, state, verification_run


def connection(pg, name):
    """Point the old host at a single disposable fixture database."""
    return dict(os.environ, ConnectionStrings__Orders=(
        f"Host=127.0.0.1;Port={pg.port};Database={name};Username=postgres;Password=fixture-only"))


def freeze(conventional, cohesive, output):
    """Capture each physical layout once, and prove each restored snapshot through the old app."""
    with verification_run(output, "inherited-order", Mismatch) as pg:
        seed = output / "seed.json"
        seed.write_text(json.dumps(dict(orders=[dict(id="legacy", status="Submitted", remaining=3)],
                                        inventory=[], reservations=[])))
        records = {}
        for arm, folder in (("conventional", conventional), ("cohesive", cohesive), ("cohesive-mcp", cohesive)):
            pg.condition = arm
            checks = []
            layout = "conventional" if arm == "conventional" else "cohesive"
            dump = output / f"{layout}.dump"
            db = ["docker", "exec", pg.container]
            if arm != "cohesive-mcp":
                capture(*db, "createdb", "-U", "postgres", layout)
                env = connection(pg, layout)
                run("dotnet", str(folder / HOST_DLL), "--seed", str(seed), env=dict(env, FULFILLMENT_SETUP="1"))
                with serve(folder, output, env) as api:
                    expect("pack", shipping(api, "pack"), (200, dict(id="legacy", status="Packed")), checks)
                    expect("hold", shipping(api, "hold"), (200, state(3, True)), checks)
                with dump.open("wb") as sink:
                    subprocess.run([*db, "pg_dump", "-Fc", "-U", "postgres", layout], stdout=sink, check=True)
            target = arm + "-restored"
            capture(*db, "createdb", "-U", "postgres", target)
            with dump.open("rb") as source:
                subprocess.run(["docker", "exec", "-i", pg.container, "pg_restore", "--exit-on-error",
                                "--single-transaction", "-U", "postgres", "-d", target], stdin=source, check=True)
            with serve(folder, output, connection(pg, target)) as api:
                expect("restored-held-order", shipping(api), (200, state(3, True)), checks)
                expect("restored-order-denies-shipping", shipping(api, "ship", 1),
                       (409, dict(code="NotShippable")), checks)
                expect("rejection-preserves-state", shipping(api), (200, state(3, True)), checks)
            records[arm] = dict(snapshot=dump.name, sha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
                                assertions=checks)
        pg.report(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("conventional", "cohesive", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    freeze(args.conventional.resolve(), args.cohesive.resolve(), args.output.resolve())
