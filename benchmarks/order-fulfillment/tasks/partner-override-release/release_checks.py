"""Observe I7.1 through HTTP, source traces and independent PostgreSQL commit witnesses."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email.parser import Parser
import json

from audit_release import HERE, i7
from grade_release import command, serve
from intake_checks import request, require

checks = i7.checks
fixture = checks.formats.checks.fixture
recovery = checks.recovery
intake = i7.intake
STALE = (409, {"code": "OverrideChanged"})
UNKNOWN = (409, {"code": "PartnerDateUnknown"})
OK = (204, None)
PROMISE = "2027-02-02"
NOTE = "Side entrance"


def delivery(host, token, route, *, post=False, identity=None, lose=False):
    """Read the public override header or issue a release. Only a deliberate disconnect may drop HTTP."""
    args = ["curl", "-qsS", "-i", "--max-time", "12"]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    if identity is not None:
        args.extend(["-H", "Override-Id: " + identity if identity else "Override-Id;"])
    if post:
        args.extend(["-X", "POST", "-H", "X-Actor: forged"])
    if lose:
        args.extend(["-H", "X-Fixture-Lose: yes"])
    url = "http://127.0.0.1:5088" + route + "/delivery" + ("/release" if post else "")
    reply = command(host, *args, url, check=False)
    if lose and reply.returncode in (52, 56) and not reply.stdout:
        return None
    reply.check_returncode()
    head, _, body = reply.stdout.partition("\n\n")
    status = int(head.split()[1])
    if post:
        return status, json.loads(body) if status == 409 and body else body or None
    ids = Parser().parsestr(head.partition("\n")[2]).get_all("Override-Id", [])
    require("delivery/header-count", len(ids) <= 1, True)
    return status, json.loads(body) if status == 200 else None, ids[0] if ids else None


@contextmanager
def race_barrier(db, table):
    """Hold the first writer until PostgreSQL sees a second writer blocked by it."""
    # Only a transaction with a real waiter can leave the witness. No sleep selects the winner.
    intake.sql(db, f"""
        CREATE TABLE overlap_seen(pid int);
        CREATE FUNCTION wait_for_writer() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT FROM overlap_seen) THEN RETURN NULL; END IF;
            PERFORM pg_advisory_xact_lock(4801,941);
            FOR i IN 1..700 LOOP
                IF EXISTS (SELECT FROM pg_locks l WHERE NOT l.granted
                           AND pg_backend_pid() = ANY(pg_blocking_pids(l.pid))) THEN
                    INSERT INTO overlap_seen VALUES(pg_backend_pid());
                    RETURN NULL;
                END IF;
                PERFORM pg_sleep(0.01);
            END LOOP;
            RAISE EXCEPTION 'missing second writer';
        END $$;
        CREATE CONSTRAINT TRIGGER hold_writer AFTER UPDATE ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION wait_for_writer();
    """)
    try:
        yield
        if intake.scalar(db, "SELECT count(*) FROM overlap_seen") != "1":
            raise RuntimeError("Missing commit-order witness")
    finally:
        intake.sql(db, "DROP FUNCTION wait_for_writer() CASCADE; DROP TABLE overlap_seen")


def exercise(host, db, store, tokens, source, actors, matching, *, extended):
    """Upgrade a protected order, distinguish the two histories and exercise recovery on the full run."""
    table = i7.oracle.INTAKE[store]
    layout = intake.LAYOUTS[store]
    route = i7.oracle.path(actors["partner-b"])
    other = i7.oracle.path(actors["partner-a"])
    token = tokens["ACTIVITY_A"]
    if matching:
        fixture(source, "touch", "/tmp/match")

    def terms(label, date, owner=None, target=route, note=NOTE):
        """Check the exact delivery and whether it has a live identifier."""
        status, body, identity = delivery(host, token, target)
        require(label, (status, body), (200, dict(requestedShipDate=date, deliveryNote=note, protectedBy=owner or "")))
        require(label + "/identity", bool(identity) if owner else identity, True if owner else None)
        return identity

    def release(identity, target=route, who="ACTIVITY_A", lose=False):
        """Submit a console command using only the opaque identity observed in the response."""
        return delivery(host, tokens.get(who), target, post=True, identity=identity, lose=lose)

    def protect(target=route):
        """Renew the same promise and read back its new identity."""
        require("protect", i7.oracle.reschedule(host, token, target, PROMISE), 204)
        return terms("protected", PROMISE, "operator-a", target, NOTE if target == route else "")

    def page(index):
        """Release precisely one provider gate and wait for confirmed progress."""
        checks.await_idle(host, source, f"page-{index}", index + 1, gate=index)

    def versions(include_intake=True):
        """Detect hidden rewrites on no-ops and any stock, decision or cursor changes on release."""
        tables = ["skipped_dates", i7.formats.recovery.PROGRESS[store]]
        if include_intake:
            tables.append(table)
        rows = [intake.scalar(db, f"SELECT md5(jsonb_agg((xmin::text,t) ORDER BY to_jsonb(t))::text) FROM {t} t")
                for t in tables]
        return checks.prior.business_versions(db, layout), rows, request(host, token, route + "/origin")

    def history():
        """Require immutable explanations for both protected proposals and no spurious skips."""
        for revision, date in ((5, "2027-02-03"), (6, None), (7, None), (8, "2027-02-04"), (9, None)):
            expected = (200, i7.oracle.decision(date, PROMISE, "operator-a")) if date else (404, None)
            require(f"decision/{revision}", request(host, token, f"{route}/decisions/{revision}"), expected)

    with serve(host):
        checks.await_idle(host, source, "upgrade", 0)
        original = terms("legacy", PROMISE, "operator-a")
        before = versions()
        require("legacy/unknown", release(original), UNKNOWN)
        for who, status in i7.oracle.TRUST:
            require("access/" + str(who), release(original, who=who)[0], status)
        for missing in (None, ""):
            require("missing-header", release(missing)[0], 400)
        require("absent", release(original, "/orders/not-found")[0], 404)
        require("wrong-promise", release("different"), STALE)
        require("refusals/no-write", versions(), before)
        page(0)
        require("omission/unknown", release(original), UNKNOWN)
        page(1)
        page(2)
        require("identity/amended", terms("amended", PROMISE, "operator-a"), original)
        page(3)
        history()

    start = len(checks.trace(source))
    with serve(host):
        checks.await_idle(host, source, "reopen", 4, start)
        require("identity/restart", terms("reopened", PROMISE, "operator-a"), original)
        before = versions()
        if extended:
            with ThreadPoolExecutor(1) as pool, recovery.interrupt(db, table, "TRUE"):
                pending = pool.submit(release, original, lose=True)
                recovery.wait_for_commit(db)
                require("rollback/invisible", versions(), before)
                recovery.stop(host)
                require("rollback/disconnect", pending.result(), None)

    with serve(host):
        require("restart/no-writes", versions(), before)
        require("identity/restored", terms("restored", PROMISE, "operator-a"), original)
        unaffected = versions(False)
        fixture(source, "touch", "/tmp/offline")
        if extended:
            require("lost/disconnect", release(original, lose=True), None)
            require("lost/committed", command(host, "cat", "/tmp/released").stdout, "204")
        else:
            require("release", release(original), OK)
        expected = PROMISE if matching else "2027-02-04"
        terms("fallback/matching" if matching else "fallback/omitted", expected)
        require("release/isolated", versions(False), unaffected)
        require("origin/position", request(host, token, route + "/origin")[1]["revision"], 9)
        history()
        recovery.stop(host)

    fixture(source, "rm", "/tmp/offline")
    with serve(host):
        terms("released/restart", expected)
        before = versions()
        require("retry", release(original), OK)
        require("retry/no-write", versions(), before)
        page(4)
        terms("normal", "2027-02-06")
        first = protect()
        second = protect()
        require("renew", len({first, second, original}), 3)
        require("stale/release", release(first), STALE)
        require("lost/delayed", release(original), STALE)
        require("renew/retained", terms("renewed", PROMISE, "operator-a"), second)
        foreign = protect(other)
        require("partner-boundary", release(second, other), STALE)
        require("partner/unknown", release(foreign, other), UNKNOWN)
        require("renew/release", release(second), OK)
        terms("renew/fallback", "2027-02-06")
        known = checks.prior.order_keys(db, layout)
        page(5)
        added = checks.prior.order_keys(db, layout) - known
        require("new/count", len(added), 1)
        new = i7.oracle.path(added.pop())
        require("new/release", release(protect(new), new), OK)
        terms("new/fallback", "2027-02-08", target=new, note="")
        if extended:
            for gate, release_first in ((6, True), (7, False)):
                identity = protect()
                with ThreadPoolExecutor(1) as pool, race_barrier(db, table):
                    pending = pool.submit(release, identity) if release_first else pool.submit(page, gate)
                    recovery.wait_for_commit(db)
                    if release_first:
                        page(gate)
                        result = pending.result()
                    else:
                        result = release(identity)
                        pending.result()
                require(f"race/{gate}", result, OK)
                terms(f"race/{gate}/date", "2027-02-11" if release_first else "2027-02-12")
                skip = (404, None) if release_first else (200, i7.oracle.decision("2027-02-12", PROMISE, "operator-a"))
                require(f"race/{gate}/decision", request(host, token, f"{route}/decisions/{gate+5}"), skip)
        history()
        require("partner/retained", terms("other", PROMISE, "operator-a", other, ""), foreign)
        require("free", intake.counts(db, layout)[2], 0)
    pages = [r[1] for r in checks.trace(source) if r[2] == "page"]
    require("pages", pages, list(range(8 if extended else 6)))
    require("source/protocol", sorted({r[2] for r in checks.trace(source)} - {"page", "idle", "offline"}), [])
    return dict(kind="passed", restored=expected, pages=pages, commitOrders=2 if extended else 0,
                interrupted=extended, lostReply=extended)


def known_dates(host, db, tokens, actors, store):
    """With both providers absent, use a current decision and an unprotected I7 date as positive evidence."""
    token = tokens["ACTIVITY_A"]
    protected = i7.oracle.path(actors["partner-b"])
    other = i7.oracle.path(actors["partner-a"])
    physical = checks.prior.business_versions(db, intake.LAYOUTS[store])
    with serve(host):
        require("known/current", request(host, token, protected + "/decisions/5"),
                (200, i7.oracle.decision("2027-02-03", PROMISE, "operator-a")))
        require("known/free", delivery(host, token, other),
                (200, dict(requestedShipDate="2027-02-07", deliveryNote="", protectedBy=""), None))
        require("known/edit", i7.oracle.reschedule(host, token, other, PROMISE), 204)
        identities = {target: delivery(host, token, target)[2] for target in (protected, other)}
    with serve(host):
        for label, target, day, note in (("current", protected, "03", NOTE), ("free", other, "07", "")):
            require("known/release-" + label, delivery(host, token, target, post=True, identity=identities[target]), OK)
            require("known/restored-" + label, delivery(host, token, target),
                    (200, dict(requestedShipDate="2027-02-" + day, deliveryNote=note, protectedBy=""), None))
        require("known/stock", checks.prior.business_versions(db, intake.LAYOUTS[store]), physical)
    return dict(kind="passed", offline=True, currentDecision="2027-02-03", unprotected="2027-02-07")
