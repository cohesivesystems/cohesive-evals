"""Check the deployed relation's SQL boundary and the admission error for direct Unicode ordering."""
import argparse
import json
from pathlib import Path

from cohesive_evals.postgres import executed_select_plans
from qualify import DLL, HERE, carried_database, command, compiled_host, exercise, get, serve, sql


def capture_query(host, db):
    """Enable PostgreSQL plan logging for new connections and capture a single real page request."""
    sql(db, """ALTER DATABASE orders SET session_preload_libraries = 'auto_explain';
               ALTER DATABASE orders SET auto_explain.log_min_duration = 0;
               ALTER DATABASE orders SET auto_explain.log_analyze = on;
               ALTER DATABASE orders SET auto_explain.log_format = 'json';""")
    with serve(host):
        status, rows = get(host, "/locations/A/pick-list")
        if status != 200 or len(rows) != 50:
            raise AssertionError("Expected a complete page from the instrumented host")
    plans = executed_select_plans(db, "picking_orders")
    if len(plans) != 1:
        raise RuntimeError(f"Expected one executed picking statement, found {len(plans)}")
    record = plans[0]
    query = record["Query Text"].upper()
    if not all(fragment in query for fragment in ("GROUP BY", "SUM(", "LEFT JOIN", "BOOL_AND(", "LIMIT")):
        raise AssertionError("Expected demand, stock coverage and the result bound in the executed SQL")
    return record


def check_bound(host, db):
    """Use a separate location to check 120 eligible rows, then add one and require an explicit failure."""
    keys = [f"bound-{i:03d}" for i in range(121)]
    seed = dict(orders=[dict(id=key, status="Packed", remaining=1) for key in keys],
                inventory=[], reservations=[])
    command(host, "sh", "-ec", 'printf "%s" "$1" >/tmp/bound.json', "sh", json.dumps(seed))
    command(host, "env", "FULFILLMENT_SETUP=1", "dotnet", DLL, "--seed", "/tmp/bound.json")
    sql(db, """INSERT INTO picking_assignment SELECT order_id, 'bound', 0 FROM cohesive_orders
                   WHERE order_id LIKE 'bound-%' AND order_id <> 'bound-120';
               INSERT INTO picking_line SELECT order_id, order_id, 'x', 1 FROM cohesive_orders
                   WHERE order_id LIKE 'bound-%';
               INSERT INTO picking_stock VALUES ('bound','x',1);""")
    with serve(host):
        expected = [dict(orderId=key, priority=0) for key in keys[:50]]
        if get(host, "/locations/bound/pick-list") != (200, expected):
            raise AssertionError("Incorrect ordinal page at the declared reader bound")
        sql(db, "INSERT INTO picking_assignment VALUES ('bound-120','bound',0)")
        status = command(host, "curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                         "http://127.0.0.1:5088/locations/bound/pick-list").stdout
        log = command(host, "cat", "/tmp/web.log").stdout
        if status != "500" or "row bound" not in log:
            raise AssertionError(f"Expected a row-bound failure at 121, got {status}: {log[-1600:]}")
    return dict(at120="complete page", at121="row-bound failure")


def audit(work, archive, ordered_control):
    """Run the independent fixture, then inspect SQL or check the compiled unsupported variant."""
    digest = json.loads((archive / "checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, archive / "database.dump", digest) as db:
            sql(db, (HERE / "repairs/read-model.sql").read_text())
            if ordered_control:
                run = command(host, "timeout", "8", "dotnet", DLL, check=False)
                diagnostic = "Canonical ordinal text ordering lacks compatible PostgreSQL collation and constrained-domain evidence."
                if run.returncode in (0, 124) or f"REL2255: {diagnostic}" not in run.stderr:
                    raise AssertionError(f"Expected rejection at registration: {run.stderr[:1600]}")
                return dict(code="REL2255", diagnostic=diagnostic)
            grade = exercise(host, db)
            plan = capture_query(host, db)
            return dict(checks=grade["checks"], sql=plan["Query Text"], parameters=plan.get("Query Parameters"),
                        plan=plan["Plan"], readerBoundary=check_bound(host, db))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ordered-control", action="store_true")
    args = parser.parse_args()
    result = audit(args.work.resolve(), HERE / "evidence/cohesive", args.ordered_control)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
