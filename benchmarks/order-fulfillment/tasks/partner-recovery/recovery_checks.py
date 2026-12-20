"""Observe I4 crash windows against I3's partner and the inherited warehouse oracle."""

from contextlib import contextmanager
from pathlib import Path
import sys
import time
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-backfill"))
import backfill_checks as checks
from grade_release import command, serve
from intake_checks import require, verify_order

prior = checks.prior
intake = prior.qualify_intake


def stop(host):
    """Kill only the isolated application. Its PostgreSQL and partner containers survive."""
    command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


@contextmanager
def interrupt(db, table, condition):
    """Trap one transaction just before commit. This is a barrier, never an outcome oracle."""
    # Only evaluator-owned layout identifiers and predicates reach the DDL.
    intake.sql(db, f"""
        CREATE FUNCTION pause_import() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF {condition} THEN
                PERFORM pg_advisory_xact_lock(4801, 941);
                PERFORM pg_sleep(60);
                RAISE EXCEPTION 'grader missed the interruption';
            END IF;
            RETURN NULL;
        END;
        $$;
        CREATE CONSTRAINT TRIGGER interrupt_import AFTER INSERT OR UPDATE ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pause_import();
    """)
    try:
        yield
    finally:
        # A backend can finish COMMIT after a client dies. Abort the trapped transaction
        # before releasing the fixture. No lock or process survives into the next host.
        intake.sql(db, f"SELECT pg_terminate_backend(pid, 5000) FROM pg_locks WHERE {WITNESS}")
        intake.sql(db, "SET lock_timeout = '5s'; DROP FUNCTION pause_import() CASCADE")


WITNESS = "locktype='advisory' AND classid=4801 AND objid=941 AND objsubid=2 AND granted"


def wait_for_commit(db):
    """A missed database barrier is a fixture error and cannot count as a detected defect."""
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if intake.scalar(db, f"SELECT count(*) FROM pg_locks WHERE {WITNESS}") == "1":
            return
        time.sleep(.08)
    raise RuntimeError("Expected one blocked commit")


def positions(rows, stream):
    """Keep source-visible cursor indices, including requests with outstanding replies."""
    return [index for name, index, _ in rows if name == stream]


def check_resume(rows):
    """Both workers must resume at their own last confirmed token after the second loss."""
    require("resume/live", positions(rows, "live")[:1], [1])
    require("resume/archive", positions(rows, "archive")[:1], [1])


def check_restart(rows):
    """Archive exhaustion survives replacement, while the live cursor remains active."""
    require("complete/archive", positions(rows, "archive"), [])
    live = positions(rows, "live")
    require("complete/live", len(live) >= 3 and set(live) == {2}, True)


def partial_version(db, layout, key):
    """Compare the committed prefix across replay using a hex literal for the opaque ID."""
    target = key.encode().hex()
    return intake.scalar(db, f"""
        SELECT xmin::text FROM {layout['orders']}
        WHERE {layout['key']} = convert_from(decode('{target}', 'hex'), 'UTF8')
    """)


def exercise(host, db, layout, progress_table, provider, tokens, seeded):
    """Kill three hosts and require physical effects, public history and source progress to agree."""
    baseline, original, (ids, stock) = seeded
    operator = tokens["ACTIVITY_A"]
    overlap, increase, _, decrease = prior.STEPS
    # The first archive page contains two orders. The second is still uncommitted.
    with interrupt(db, layout["reservations"],
                   f"(SELECT available FROM {layout['inventory']} WHERE sku='sample-stock') = 1"):
        with serve(host):
            wait_for_commit(db)
            stop(host)
    require("partial/ack", positions(checks.trace(provider), "archive"), [0])
    before, reservations = baseline
    require("partial/effects", intake.counts(db, layout), (len(before) + 3, reservations + 3, 2))
    key, = prior.order_keys(db, layout) - before - set(ids.values())
    # Each restore starts with the original IDs, even when generated IDs are deterministic.
    ids = {**ids, prior.NEW[0]: key}
    prefix_version = partial_version(db, layout, key)
    first = dict(orderId=key, partner="partner-a", externalId="ext-18", revision=1)

    with serve(host):
        rows = checks.await_event(host, provider, "partial/retry", ["archive", 1, "waiting"])
        partial = positions(rows, "archive")
        require("partial/pages", partial, [0, 0, 1])
        require("partial/no-rewrite", partial_version(db, layout, key), prefix_version)
        verify_order(host, operator, "/orders/" + quote(key, safe=""), first, 1, 1)
        ids, stock = prior.observe(host, db, layout, operator, baseline, overlap, ids, stock)
        checks.await_event(host, provider, "increase/live", ["live", 1, "idle"], 2, "live-0")
        ids, stock = prior.observe(host, db, layout, operator, baseline, increase, ids, stock)

        # No archive checkpoint can advance while its next response is withheld.
        with interrupt(db, progress_table, "TRUE"):
            checks.fixture(provider, "touch", "/tmp/live-1")
            wait_for_commit(db)
            ids, stock = prior.observe(host, db, layout, operator, baseline, decrease, ids, stock)
            versions = prior.business_versions(db, layout)
            stop(host)
    rows = checks.trace(provider)
    acknowledged_early = 2 in positions(rows, "live")
    require("committed/ack", acknowledged_early, False)
    start = len(rows)

    with serve(host):
        checks.await_event(host, provider, "resume/archive-ready", ["archive", 1, "waiting"], 2)
        rows = checks.await_event(host, provider, "resume/live-ready", ["live", 2, "idle"], 2)
        check_resume(rows[start:])
        require("resume/no-writes", prior.business_versions(db, layout), versions)
        ids, stock = prior.observe(host, db, layout, operator, baseline, decrease, ids, stock)
        earlier = checks.retained(host, operator, ids)
        checks.await_event(host, provider, "resume/stale", ["archive", 2, "waiting"], gate="archive-1")
        require("stale/no-writes", prior.business_versions(db, layout), versions)
        rows = checks.await_event(host, provider, "archive/drain", ["archive", 3, "idle"], gate="archive-2")
        idle = ["live", 2, "idle"]
        checks.await_event(host, provider, "archive/done", idle, rows.count(idle) + 3)
        checks.check_tail(host, db, layout, operator, baseline, ids, stock, earlier)
        final = prior.business_versions(db, layout)
        stop(host)

    rows = checks.trace(provider)
    start_last = len(rows)
    with serve(host):
        rows = checks.await_event(host, provider, "complete/polling", idle, rows.count(idle) + 3)
        check_restart(rows[start_last:])
        checks.check_tail(host, db, layout, operator, baseline, ids, stock, earlier)
        prior.check_push(host, tokens["partner_a"], original)
        require("complete/no-writes", prior.business_versions(db, layout), final)
        check_restart(checks.trace(provider)[start_last:])
    resumed = {name: positions(rows[start:], name)[0] for name in ("live", "archive")}
    return dict(kills=3, partial=partial, acknowledgedEarly=acknowledged_early, resume=resumed,
                afterCompletion=rows[start_last:start_last + 3])
