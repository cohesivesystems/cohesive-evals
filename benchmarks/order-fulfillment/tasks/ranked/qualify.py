"""Grade whole ordered pages through HTTP after SQL writer commits, lifecycle changes and a restart."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "remainder"))
from grade import DLL, WrongObservation, carried_database, command, compiled_host, get, http, serve
from grade_release import DOTNET
from rollback import sql
from page_oracle import Order, page


def quote(value):
    """Encode only evaluator-owned text as a PostgreSQL literal for fixture writes."""
    return "'" + value.replace("'", "''") + "'"


def add_rows(table, rows):
    """Produce fixture-only SQL for an ordered list of known table columns."""
    values = ["(" + ",".join(str(v) if isinstance(v,int) else quote(v) for v in row) + ")" for row in rows]
    return f"INSERT INTO {table} VALUES " + ",".join(values) + ";"


def exercise(host, db, *, runtime=DOTNET, insert_orders=None):
    """Load one deterministic cohort, grade committed cuts and preserve the existing cancelled ledger."""
    ids = [f"P{i:03}" for i in range(118)] + ["\ue000", "\U00010000"]
    orders = {key: Order("Packed",2) for key in ids}
    assignments = {key: ("B" if i < 16 else "A", 10 if 16 <= i < 65 else 0 if i < 118 else 5)
                   for i,key in enumerate(ids)}
    lines = {key: [("x",1),("x",1)] for key in ids}
    stock = {(site,"x"):2 for site in ("A","B")}
    seed = dict(orders=[dict(id=k,status="Packed",remaining=2) for k in ids], inventory=[], reservations=[])
    if insert_orders:
        insert_orders(db, seed["orders"])
    else:
        command(host,"sh","-ec",'printf "%s" "$1" > /tmp/picks.json',"sh",json.dumps(seed))
        command(host,"env","FULFILLMENT_SETUP=1","dotnet",DLL,"--seed","/tmp/picks.json")
    sql(db,"BEGIN;" + add_rows("picking_assignment", [(k,*v) for k,v in assignments.items()]) +
        add_rows("picking_line", [(f"{k}-{i}",k,sku,q) for k,ticket in lines.items() for i,(sku,q) in enumerate(ticket)]) +
        add_rows("picking_stock",[(s,k,v) for (s,k),v in stock.items()]) + "COMMIT;")
    checks = []

    def expect(label, site):
        """Poll outside the candidate until the entire independently calculated page is visible."""
        wanted = (200, page(site, orders, assignments, lines, stock))
        deadline = time.monotonic() + 2
        while True:
            observed = get(host, f"/locations/{site}/pick-list")
            if observed == wanted and time.monotonic() <= deadline:
                checks.append(label)
                return
            if time.monotonic() >= deadline:
                raise WrongObservation(label, wanted, observed)
            time.sleep(.05)

    def change_order(op, quantity=None):
        """Apply a lifecycle change through the already-qualified public endpoint."""
        if http(host, op, quantity, "P016")[0] != 200:
            raise WrongObservation(op,200,"command did not succeed")

    with serve(host, runtime=runtime):
        for site in ("A","B","missing"):
            expect("initial-"+site,site)
        change_order("hold")
        orders["P016"] = Order("Packed",2,True,0)
        expect("held","A")
        change_order("release-quantity",1)
        orders["P016"] = Order("Packed",2,True,1)
        expect("partial","A")
        change_order("release-quantity",1)
        orders["P016"] = Order("Packed",2,True,2)
        expect("whole-ticket","A")
        stock["A","x"] = 1
        sql(db,"UPDATE picking_stock SET units=1 WHERE location='A'")
        expect("repeated-sku-short","A")
        expect("other-location","B")
        stock["A","x"] = 2
        sql(db,"UPDATE picking_stock SET units=2 WHERE location='A'")
        expect("stock-restored","A")
        lines["P017"] = [("x",1),("missing",1)]
        sql(db,"UPDATE picking_line SET sku='missing' WHERE id='P017-1'")
        expect("missing-stock","A")
        assignments["P018"] = ("B",100)
        sql(db,"UPDATE picking_assignment SET location='B',priority=100 WHERE order_id='P018'")
        expect("moved-from","A")
        expect("moved-to","B")
    with serve(host, runtime=runtime):
        for site in ("A","B"):
            expect("restart-"+site,site)
        status, body = get(host,"/orders/legacy/reservation-balance")
        expected = dict(id="legacy",status="Cancelled",shipped=1,cancelled=2,outstanding=0)
        if (status,body) != (200,expected) or get(host,"/inventory/widget")[1]["available"] != 9:
            raise WrongObservation("carried-ledger",expected,body)
        checks.append("carried-ledger")
    return dict(kind="passed",checks=checks,orders=len(ids))


def qualify(work, archive, sql_file, migration):
    """Isolate build, deployment and behavioral failures while restoring the exact starting archive."""
    checkpoint = json.loads((archive / "checkpoint.json").read_text())
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build",detail=(build.stdout+build.stderr)[-2400:])
        with carried_database(host,archive/"database.dump",checkpoint["databaseSha256"]) as db:
            if sql_file:
                sql(db,sql_file.read_text())
            if migration:
                command(host,"dotnet",DLL,*migration)
            return exercise(host,db)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--migration-arg", action="append")
    args = parser.parse_args()
    try:
        result = qualify(args.work.resolve(),args.archive,args.sql,args.migration_arg)
    except WrongObservation as error:
        result = error.result
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        result = dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
