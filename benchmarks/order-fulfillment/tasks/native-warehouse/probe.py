"""Probe indirect writer changes and replay a lost SDK publication checkpoint."""
from hashlib import sha256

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
    return dict(indirectSeconds=timings, versions=[before, written["_version"], after["_version"]],
                retainedClaims=1, finalClaims=0, sameLogicalDocument=True)
