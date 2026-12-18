"""Probe indirect writer changes and replay a lost SDK publication checkpoint."""
from hashlib import sha256
import subprocess

from cutover_pages import expected
from replay_fault import eventually as poll
from rollback import scalar
from verify import WrongObservation, app, check_page, converge, equal, request, serve, sql


def eventually(label, observe, predicate):
    """Keep deadline failures on the named check, distinct from fixture errors."""
    try:
        return poll(label, observe, predicate)
    except WrongObservation:
        raise
    except AssertionError as error:
        raise WrongObservation(label, "condition within deadline", str(error)) from error


def concurrent_move(host, db):
    """Hold a line edit across a committed assignment move and verify both complete pages."""
    before = {site: expected(site) for site in ("A", "B")}
    moved = {site: expected(site, moved=True) for site in before}
    missing = [row for row in moved["B"] if row["orderId"] != "P016"]
    equal("move-fixture", len(moved["B"]) - 1, len(missing))
    # Wait for the UPDATE (including its capture trigger) to finish before moving the owner.
    with subprocess.Popen(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders",
                           "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, text=True,
                          stdout=subprocess.DEVNULL) as writer:
        writer.stdin.write("SET application_name='pending_line'; BEGIN; "
                           "UPDATE picking_line SET quantity=2 WHERE order_id='P016';\n")
        writer.stdin.flush()
        try:
            ready = """SELECT count(*) FROM pg_stat_activity WHERE application_name='pending_line'
                       AND state='idle in transaction' AND query LIKE 'UPDATE picking_line%'"""
            eventually("line-in-flight", lambda: scalar(db, ready), lambda n: n == "1")
            sql(db, "UPDATE picking_assignment SET location='B',priority=200 WHERE order_id='P016'")
            for site in before:
                converge(host, site, moved[site], before[site])
            writer.stdin.write("COMMIT;\n")
        finally:
            writer.stdin.close()
            if writer.wait(timeout=10):
                raise RuntimeError("Line writer failed")

    elapsed = converge(host, "B", missing, moved["B"])
    check_page(host, "A", moved["A"])
    sql(db, "UPDATE picking_line SET quantity=1 WHERE order_id='P016'")
    converge(host, "B", moved["B"], missing)
    sql(db, "UPDATE picking_assignment SET location='A',priority=10 WHERE order_id='P016'")
    for site in before:
        converge(host, site, before[site], moved[site])
    return elapsed


def capture_writers(db, schema):
    """Check both SDK triggers against the fixture's independently known writer tables."""
    expected_tables = ["public.cohesive_orders", "public.picking_assignment",
                       "public.picking_line", "public.picking_stock"]
    for suffix in ("capture", "truncate"):
        statement = f"""
            SELECT string_agg(n.nspname || '.' || c.relname, ',' ORDER BY n.nspname, c.relname)
            FROM pg_trigger t JOIN pg_class c ON t.tgrelid = c.oid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE t.tgname = '{schema}_{suffix}' AND t.tgenabled IN ('O','A')
        """
        observed = scalar(db, statement).split(",")
        equal("physical-writers-" + suffix, expected_tables, observed)
    return observed


def exercise(host, db):
    """Observe each indirect change externally, then interrupt a real deferred commit on B."""
    # This white-box injection is specific to the pinned SDK's target-derived schema.
    schema = "cpi_" + sha256(b"warehouse-pick-pages").hexdigest()[:32]
    claims = f"SELECT count(*) FROM {schema}.dirty WHERE key='B'"
    path = "/warehouse-pick-pages/_doc/B"
    timings = {}
    with serve(host):
        equal("start", 202, app(host, "/warehouse-publications", "POST")[0])
        eventually("active", lambda: app(host, "/warehouse-publications"),
                   lambda response: response == (200, {"state": "Active"}))
        writers = capture_writers(db, schema)
        page = expected("B")
        missing = [r for r in page if r["orderId"] != "P018"]
        equal("fixture-order", 1, len(page) - len(missing))
        for name, statement in (
            ("line", "UPDATE picking_line SET quantity={} WHERE order_id='P018'"),
            ("order", "UPDATE cohesive_orders SET remaining={} WHERE order_id='P018'"),
        ):
            sql(db, statement.format(2 if name == "line" else 1))
            timings[name] = converge(host, "B", missing, page)
            sql(db, statement.format(1 if name == "line" else 2))
            timings[name + "Restored"] = converge(host, "B", page, missing)

        timings["lineAcrossMove"] = concurrent_move(host, db)
        before = request(host, path)[1]["_version"]
        sql(db, f"""CREATE SEQUENCE es_ack_failed;
            CREATE FUNCTION hold_dirty_ack() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN PERFORM nextval('es_ack_failed'); RAISE EXCEPTION 'injected lost local checkpoint'; END; $$;
            CREATE CONSTRAINT TRIGGER block_ack AFTER DELETE ON {schema}.dirty DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW WHEN (OLD.key='B') EXECUTE FUNCTION hold_dirty_ack();
            UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x';""")
        eventually("fault-fired", lambda: scalar(db, "SELECT is_called FROM es_ack_failed"), lambda v: v == "t")
    equal("claim-retained", "1", scalar(db, claims))
    written = request(host, path)[1]
    equal("destination-acknowledged", {"location": "B", "items": []}, written["_source"])
    equal("replacement", True, written["_version"] > before)
    sql(db, f"DROP TRIGGER block_ack ON {schema}.dirty")
    with serve(host):
        eventually("replayed", lambda: scalar(db, claims), lambda v: v == "0")
        after = request(host, path)[1]
        equal("same-document", written["_source"], after["_source"])
        equal("replayed-replacement", True, after["_version"] > written["_version"])
        check_page(host, "B", [])
        check_page(host, "H", expected("H"))
    return dict(physicalWriters=writers, indirectSeconds=timings, versions=[before, written["_version"], after["_version"]],
                retainedClaims=1, finalClaims=0, sameLogicalDocument=True)
