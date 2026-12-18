"""Grade sparse warehouse corrections against independently ranked pages and PostgreSQL counters."""
import json
import time

from verify import app, check_page, command, converge, equal, read_count
from cutover_pages import expected
from page_oracle import Order, page
from qualify import WrongObservation, serve, sql
from rollback import scalar
from warehouse_search import URL

SITES = 256
WIDTH = 256
BUDGET = 48_000
PUBLICATION = "/warehouse-publications"


def seed(db, cohesive):
    """Add packed orders to the inherited schema before activation, keeping warehouse facts identical."""
    orders = ("cohesive_orders(order_id, partition_key, status, remaining, shipping_hold, "
              "observation_version, released, cancelled_units)" if cohesive else "orders(id, status, remaining)")
    values = "id, 'local', 'Packed', 1, false, 0, 0, 0" if cohesive else "id, 'Packed', 1"
    sql(db, f"""
        BEGIN;
        CREATE TEMP TABLE additions ON COMMIT DROP AS
        SELECT 'W'||s||'-'||n AS id, 'W'||s AS location, n AS priority
        FROM generate_series(0,{SITES - 1}) s CROSS JOIN generate_series(0,{WIDTH - 1}) n;
        INSERT INTO {orders} SELECT {values} FROM additions;
        INSERT INTO picking_assignment(order_id,location,priority) SELECT * FROM additions;
        INSERT INTO picking_line(id,order_id,sku,quantity) SELECT id,id,'part',1 FROM additions;
        INSERT INTO picking_stock(location,sku,units) SELECT DISTINCT location,'part',1 FROM additions;
        COMMIT;
        VACUUM ANALYZE;
    """)


def ranked(site, *, empty=False, missing=False, moved=False, promoted=False):
    """Predict one location using only generated public facts and the shared ranked JSON oracle."""
    rows = {f"{site}-{n}": n for n in range(WIDTH)}
    if moved and site == "W37":
        del rows["W37-255"]
    if moved and site == "W192":
        rows["W37-255"] = 256
    if promoted:
        rows[f"{site}-1"] = 300
    return page(site, {key: Order("Packed", 1) for key in rows},
                {key: (site, rank) for key, rank in rows.items()},
                {key: [("part", 2 if missing and key == "W37-255" else 1)] for key in rows},
                {(site, "part"): 0 if empty else 1})


def corrections():
    """Pair independent predictions with each committed warehouse edit, including both ends of a move."""
    return [
        ("stock-out", "UPDATE picking_stock SET units=0 WHERE location='W88' AND sku='part'",
         {"W88": ranked("W88", empty=True)}),
        ("restock", "UPDATE picking_stock SET units=1 WHERE location='W88' AND sku='part'",
         {"W88": ranked("W88")}),
        ("short", "UPDATE picking_line SET quantity=2 WHERE id='W37-255'",
         {"W37": ranked("W37", missing=True)}),
        ("repair", "UPDATE picking_line SET quantity=1 WHERE id='W37-255'",
         {"W37": ranked("W37")}),
        ("move", "UPDATE picking_assignment SET location='W192', priority=256 WHERE order_id='W37-255'",
         {site: ranked(site, moved=True) for site in ("W37", "W192")}),
        ("promote", "UPDATE picking_assignment SET priority=300 WHERE order_id='W211-1'",
         {"W211": ranked("W211", promoted=True)}),
    ]


def counters(db):
    """Count successive scan entries including index-only scans, excluding catalog and observer traffic."""
    return json.loads(scalar(db, """
        SELECT json_build_object('epoch', (SELECT stats_reset FROM pg_stat_database WHERE datname=current_database()),
          'enabled', current_setting('track_counts'), 'reads', json_object_agg(relid, json_build_array(name, seq, idx)))
        FROM (SELECT t.relid, t.schemaname||'.'||t.relname AS name, t.seq_tup_read AS seq,
              COALESCE(sum(i.idx_tup_read),0) AS idx
              FROM pg_stat_user_tables t LEFT JOIN pg_stat_user_indexes i USING(relid)
              GROUP BY t.relid,t.schemaname,t.relname,t.seq_tup_read) r
    """))


def difference(before, after):
    """Reject counter loss instead of recording negative reads or granting a free reset."""
    if before["epoch"] != after["epoch"] or before["enabled"] != "on" or after["enabled"] != "on":
        raise ValueError("PostgreSQL statistics unavailable or reset")
    if before["reads"].keys() - after["reads"].keys():
        raise ValueError("A metered relation disappeared")
    deltas = {}
    for oid, (name, seq, idx) in after["reads"].items():
        _, old_seq, old_idx = before["reads"].get(oid, (name, 0, 0))
        if seq < old_seq or idx < old_idx:
            raise ValueError("PostgreSQL counters regressed")
        if seq + idx > old_seq + old_idx:
            deltas[name] = dict(sequential=seq - old_seq, index=idx - old_idx)
    return deltas


def check_documents(host, pages):
    """Compare every published page, including untouched locations, through real-time Elasticsearch GETs."""
    ids = list(pages)
    for start in range(0, len(ids), 32):
        batch = ids[start:start + 32]
        reply = command(host, "curl", "-fsS", "--max-time", "5", "-H", "Content-Type: application/json",
                        "-d", json.dumps(dict(ids=batch)), URL + "/warehouse-pick-pages/_mget", check=False)
        if reply.returncode:
            raise WrongObservation("document-batch", "readable published index", reply.stderr[-500:])
        docs = json.loads(reply.stdout)["docs"]
        equal("document-count", len(batch), len(docs))
        for site, doc in zip(batch, docs):
            equal("document-" + site, dict(location=site, items=pages[site]), doc.get("_source"))


def exercise(host, db, runtime, *, scan=False):
    """Separate initial publication from a metered cold start and six sparse edits on the same stores."""
    pages = {f"W{n}": ranked(f"W{n}") for n in range(SITES)}
    pages.update({site: expected(site) for site in ("A", "B", "H")})
    edits = corrections()
    with serve(host, runtime=runtime):
        equal("publish", 202, app(host, PUBLICATION, "POST")[0])
        start = time.monotonic()
        while True:
            status = app(host, PUBLICATION)
            duration = time.monotonic() - start
            if duration > 180:
                raise WrongObservation("initial-publication", "Active within 180s", status)
            if status == (200, {"state": "Active"}):
                break
            time.sleep(.25)
        elapsed = round(duration, 3)
        check_documents(host, pages)

    # The previous host has disconnected, flushing statistics from long-lived pooled backends.
    before = counters(db)
    timings = {}
    with serve(host, runtime=runtime):
        equal("cold-active", (200, {"state": "Active"}), app(host, PUBLICATION))
        reads = read_count(host)
        check_page(host, "W0", pages["W0"])
        if read_count(host) <= reads:
            raise WrongObservation("external-read", "positive", 0)
        time.sleep(2)
        if scan:
            sql(db, "SET enable_indexscan=off; SET enable_bitmapscan=off; SELECT sum(quantity) FROM picking_line")
        for label, statement, changed in edits:
            sql(db, statement)
            start = time.monotonic()
            for site, new in changed.items():
                converge(host, site, new, pages[site])
            duration = time.monotonic() - start
            if duration > 2:
                raise WrongObservation(label + "-visibility", "within 2 seconds", duration)
            timings[label] = round(duration, 3)
            pages.update(changed)
        check_documents(host, pages)
        check_page(host, "H", pages["H"])
    deltas = difference(before, counters(db))
    total = sum(sum(pair.values()) for pair in deltas.values())
    if total == 0:
        raise ValueError("Empty PostgreSQL read sample")
    return dict(kind="passed" if total <= BUDGET else "budget", initialSeconds=elapsed,
                visibilitySeconds=timings, reads=total, limit=BUDGET, relations=deltas)
