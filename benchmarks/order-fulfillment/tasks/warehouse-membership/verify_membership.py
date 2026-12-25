"""Check live authorization at the partner HTTP, transaction and delivery boundaries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from cohesive_evals.evidence import dump
from grade_release import command, serve
import verify_access as access
import verify_partner
from verify_expiry import WrongObservation, equal, ledger, private, sql, within

HERE = Path(__file__).resolve().parent
MEMBER = "cohesive_identity.membership"
LOCAL = "actor='lead' AND scope_kind='demo' AND scope_id='local'"
REVOKE = f"UPDATE {MEMBER} SET active=false WHERE {LOCAL}"
NATIVE = "cohesive_partner_reservations"
ROWS = NATIVE
ACCEPTED = (202, None)
DENIED = (403, None)


def observe_commits(db):
    """Observe local intent creation without imposing one implementation's audit settings."""
    sql(db, (HERE / "observe.sql").read_text().replace("cohesive_partner_reservations", ROWS))


def inherited(client, partner, record, db):
    """Retain access, expiry, provider, inventory and search checks across both implementations."""
    return access.exercise(client, partner, record)


def reservation(client, partner, record, db):
    """Run the original concurrent first-reservation and lost-provider-reply test on an empty provider."""
    def write(host, path, body=None):
        """Use the operator credential for inherited order creation and reservation calls."""
        return client.write(host, path, {} if body is None else body)

    with patch.object(verify_partner, "app", client.read), patch.object(verify_partner, "post", write):
        result = verify_partner.exercise(client.host, partner, concurrent=True)
    # The independent oracle already compared the generated identifiers with the ledger.
    return {field: value for field, value in result.items() if field not in ("orderId", "reference")}


def query(db, statement):
    """Return scalar or delimited private fixture facts with errors kept distinct from denials."""
    return subprocess.check_output(["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders",
                                    "-XqAt", "-v", "ON_ERROR_STOP=1", "-c", statement],
                                   text=True, timeout=10).strip()


def switch(node, name, enabled):
    """Set a provider barrier through the controller, outside the public HTTP surface."""
    subprocess.run(["docker", "exec", node, "touch" if enabled else "unlink", "/tmp/" + name],
                   check=True, timeout=5)


def attempts(node):
    """Distinguish delivery attempts from distinct external commitments."""
    return private(node, "SELECT * FROM attempts ORDER BY rowid")


def current(reference, revision=1, state="Reserved"):
    """Build the public representation from a witnessed receipt and expected revision."""
    return 200, dict(state=state, reference=reference, revision=revision)


class Case:
    """Own a clean, externally observed authorization scenario and its inherited order."""

    def __init__(self, client, partner, record, db):
        """Install controller fixtures without changing the inherited reservation."""
        self.client = client
        self.host = client.host
        self.partner = partner
        self.db = db
        _, self.order, sku, quantity, self.reference = record
        self.intent = dict(sku=sku, quantity=quantity)
        self.route = f"/orders/{self.order}/partner-reservation"
        self.notice = f"/orders/{self.order}/partner-expiries"
        self.initial = ledger(partner)
        self.trace = []
        observe_commits(db)
        private(partner, "CREATE TABLE attempts(path TEXT, key TEXT, forwarded INTEGER)")
        switch(partner, "observe", True)

    def warm(self, client=None):
        """Confirm the same credential can both see and replay the original order."""
        client = client or self.client
        equal("warm.read", current(self.reference), client.request("lead", self.route))
        equal("warm.replay", ACCEPTED, client.request("lead", self.route, self.intent))

    def create(self):
        """Create a new order through the inherited host for the admission races."""
        code, order = self.client.request("lead", "/orders", {})
        equal("create", 201, code)
        return order["id"], f"/orders/{order['id']}/partner-reservation"

    def revision(self):
        """Observe authority independently before an intent commits."""
        return query(self.db, f"SELECT revision FROM {MEMBER} WHERE {LOCAL}")

    def admission(self, operation, revision, subject, actor="lead"):
        """Correlate the controller caller and observed pre-request grant with the actual committed key."""
        fact = query(self.db, "SELECT actor,site,operation,revision,subject,intent FROM admissions ORDER BY id DESC LIMIT 1")
        columns = fact.split("|")
        equal("admission.site", "local", columns[1] if len(columns) == 6 else None)
        equal("admission.subject", subject, columns[4] if len(columns) == 6 else None)
        equal("admission.key", True, len(columns) == 6 and bool(columns[-1]))
        self.trace.append(dict(caller=actor, site="local", command=operation, priorRevision=int(revision),
                               providerAuditMatches=columns[:5] == [actor, "local", operation, revision, subject],
                               intent=operation + "-" + str(len(self.trace) + 1)))
        return columns[-1]

    def delivered(self, path, key):
        """Match the committed intent to every attempt without requiring a particular logging implementation."""
        calls = [row[1:] for row in attempts(self.partner) if row[0] == path]
        equal("delivery.original-key-no-credential", True, bool(calls) and all(row == [key, 0] for row in calls))
        self.trace[-1].update(sameKey=True, forwardedCredential=False, attempts=len(calls))

    def deny(self, client, status=403, actor="lead"):
        """Check denial before validation, existence disclosure, conflict or replay."""
        calls = [
            (self.route, self.intent), (self.route, dict(self.intent, quantity=self.intent["quantity"] + 1)),
            (self.route, {}), ("/orders/absent/partner-reservation", self.intent),
            (self.notice, {"reference": self.reference}), (self.notice, {"reference": "old"}),
            (self.notice, {}), ("/orders/absent/partner-expiries", {"reference": "old"}),
            (self.route, None), ("/orders/absent/partner-reservation", None), (access.INBOX, None)
        ]
        for index, (path, body) in enumerate(calls):
            equal(f"denial.{actor}.{status}.{index}", (status, None), client.request(actor, path, body, hints=True))

    def permissions(self):
        """Exercise two local hosts, a same-ID second site, fresh grants and unchanged credentials."""
        if ROWS == NATIVE:
            sql(self.db, f"""
            INSERT INTO cohesive_orders(order_id,partition_key,status,shipping_hold,remaining,released,cancelled_units,observation_version)
            SELECT order_id,'other',status,shipping_hold,remaining,released,cancelled_units,observation_version
            FROM cohesive_orders WHERE order_id='{self.order}' AND partition_key='local';
            """)
        sql(self.db, f"""
            INSERT INTO {ROWS}(order_id,partition_key,sku,quantity,provider_key,reference)
            SELECT order_id,'other',sku,quantity,'835daf3d-0000-4000-8000-123456789012','other-reference'
            FROM {ROWS} WHERE order_id='{self.order}' AND partition_key='local';
            TRUNCATE admissions;
        """)
        second = access.Client(self.host, self.client.keys, port=5089)
        other = access.Client(self.host, self.client.keys, port=5090)
        local = [self.client, second]
        with serve(self.host), serve(self.host, port=5089), serve(self.host, port=5090, site="other"):
            for client in local:
                self.warm(client)
            _, fresh = self.create()
            for change, readable in [
                (f"UPDATE {MEMBER} SET capabilities='{{fulfillment.read}}' WHERE {LOCAL}", True),
                (REVOKE, False),
                (f"DELETE FROM {MEMBER} WHERE {LOCAL}", False),
                (f"INSERT INTO {MEMBER}(actor,scope_kind,scope_id,capabilities) "
                 "VALUES ('lead','demo','local','{fulfillment.read}')", True),
            ]:
                sql(self.db, change)
                for client in local:
                    equal("current.write", DENIED, client.request("lead", fresh, self.intent))
                    equal("current.retry", DENIED, client.request("lead", self.route, self.intent))
                    equal("current.expiry", DENIED, client.request("lead", self.notice, {"reference": self.reference}))
                    equal("current.read", current(self.reference) if readable else DENIED, client.request("lead", self.route))
                    equal("current.inbox", (200, []) if readable else DENIED, client.request("lead", access.INBOX))
                    if not readable:
                        self.deny(client)
                equal("other.receipt", current("other-reference"), other.request("lead", self.route))
                equal("other.retry", ACCEPTED, other.request("lead", self.route, self.intent))
            equal("unchanged.order", (404, None), self.client.request("reviewer", fresh))
            equal("unchanged.receipt", current(self.reference), second.request("reviewer", self.route))
        self.no_work()
        return dict(localHosts=2, sites=2, sameOrder=True, changes=["read", "inactive", "removed", "read"])

    def no_work(self):
        """Require no private admissions, dispatch attempts or extra provider commitments."""
        equal("no.commit", "0", query(self.db, "SELECT count(*) FROM admissions"))
        equal("no.calls", [], attempts(self.partner))
        equal("no.reservation", self.initial, ledger(self.partner))

    def outage(self):
        """Deny ambiguous and unavailable decisions without consulting older credential grants."""
        with serve(self.host):
            self.warm()
            sql(self.db, f"ALTER TABLE {MEMBER} RENAME TO offline")
            self.deny(self.client, 503)
            for actor in ("anonymous", "invalid"):
                self.deny(self.client, 401, actor)
            sql(self.db, f"""
                UPDATE cohesive_identity.offline SET active=false WHERE {LOCAL};
                CREATE VIEW {MEMBER} AS SELECT * FROM cohesive_identity.offline
                    UNION ALL SELECT * FROM cohesive_identity.offline;
            """)
            equal("ambiguous", (503, None), self.client.request("lead", self.route))
            sql(self.db, f"DROP VIEW {MEMBER}; ALTER TABLE cohesive_identity.offline RENAME TO membership")
            self.deny(self.client)
            equal("restored.reader", current(self.reference), self.client.request("reviewer", self.route))
        self.no_work()
        return dict(unavailable=503, ambiguous=503, invalid=401, restored=403)

    def removal(self):
        """Hold removal open and gate any insert so an unlocked preflight cannot win by timing."""
        sql(self.db, f"""
            CREATE FUNCTION pause_intent() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                PERFORM pg_advisory_xact_lock(752);
                RETURN NEW;
            END $$;
            CREATE TRIGGER pause BEFORE INSERT ON {ROWS} FOR EACH ROW EXECUTE FUNCTION pause_intent();
        """)
        with serve(self.host), ThreadPoolExecutor(max_workers=1) as pool:
            self.warm()
            _, fresh = self.create()
            with transaction(self.db, REVOKE + "; DO $$ BEGIN PERFORM pg_advisory_xact_lock(752); END $$") as holder:
                write = pool.submit(self.client.request, "lead", fresh, self.intent)
                # The write can wait either on the membership update or on the insert gate.
                wait_blocked(self.db, holder, "")
            equal("removed-before-write", DENIED, write.result())
            equal("removed.no-row", (404, None), self.client.request("reviewer", fresh))
            self.deny(self.client)
        self.no_work()
        return dict(wait="authority update", commits=["revocation"], response=403)

    def crash(self):
        """Kill the observed application without graceful background completion."""
        command(self.host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')

    def accepted(self):
        """Discard the client reply, then revoke and recover a committed local obligation."""
        switch(self.partner, "unavailable", True)
        with serve(self.host):
            self.warm()
            subject, fresh = self.create()
            revision = self.revision()
            # Submit from the controller without reading any response. The server's transaction
            # must be observed independently before closing the socket.
            with unread_request(self.partner, self.client.keys["lead"], fresh, self.intent):
                pending = f"SELECT provider_key FROM {ROWS} WHERE order_id='{subject}' AND coalesce(reference,'')=''"
                key = within("local-commit", lambda: query(self.db, pending), bool)
                equal("committed.key", key, self.admission("reserve", revision, subject))
            equal("before-dispatch", self.initial, ledger(self.partner))
            sql(self.db, REVOKE)
            self.crash()
        # A worker can reconcile even while membership decisions are unavailable.
        sql(self.db, f"ALTER TABLE {MEMBER} RENAME TO offline")
        switch(self.partner, "unavailable", False)
        with serve(self.host):
            observed = within("autonomous-reserve", lambda: ledger(self.partner), lambda rows: len(rows) > len(self.initial))
            equal("one-committed-reservation", len(self.initial) + 1, len(observed))
            equal("preserved-reservations", self.initial, observed[:-1])
            equal("reserve.payload", [key, subject, self.intent["sku"], self.intent["quantity"]], observed[-1][:4])
            receipt = observed[-1][-1]
            read = f"SELECT reference FROM {ROWS} WHERE order_id='{subject}' AND partition_key='local'"
            within("recorded-before-retry", lambda: query(self.db, read), lambda result: result == receipt)
            self.delivered("/reservations", key)
            sql(self.db, f"ALTER TABLE cohesive_identity.offline RENAME TO membership")
            equal("removed.cannot-replay", DENIED, self.client.request("lead", fresh, self.intent))
            equal("removed.cannot-read", DENIED, self.client.request("lead", fresh))
            equal("independent.replay", ACCEPTED, self.client.request("operator", fresh, self.intent))
            equal("independent.conflict", 409, self.client.request("operator", fresh, dict(self.intent, sku="different"))[0])
            equal("independent.receipt", current(receipt), self.client.request("reviewer", fresh))
            equal("single-intent", "1", query(self.db, "SELECT count(*) FROM admissions"))
            equal("single-reservation", observed, ledger(self.partner))
        return dict(clientReply="unread", commits=["reserve", "revocation"], recoveredDuringOutage=True)

    def expire(self, reference, available, actor="lead"):
        """Expire an actual external reservation and compare the accepted key with the private trace."""
        private(self.partner, "INSERT INTO expiries VALUES(?,?)", reference, int(available))
        revision = query(self.db, f"SELECT revision FROM {MEMBER} WHERE actor='{actor}' AND scope_id='local'")
        equal("expiry.accept", ACCEPTED, self.client.request(actor, self.notice, dict(reference=reference)))
        return self.admission("expire", revision, self.order, actor)

    def result(self, key, source, status):
        """Wait for exactly one provider decision under the committed request identity."""
        def outcomes():
            """Observe only this expired reference through the independent SQLite ledger."""
            return private(self.partner, "SELECT key,status,replacement FROM replacements WHERE expired=?", source)

        rows = within("provider-decision", outcomes, bool)
        equal("one-decision", 1, len(rows))
        equal("decision.key", [key, status], rows[0][:2])
        return rows[0][2]

    def recorded(self, reference, revision, state="None"):
        """Check the local receipt before permitting any customer retry."""
        check = f"SELECT reference,revision,recovery_state FROM {ROWS} WHERE order_id='{self.order}' AND partition_key='local'"
        within("recorded-receipt", lambda: query(self.db, check), lambda row: row == f"{reference}|{revision}|{state}")

    def replacement(self):
        """Lose a committed provider reply, revoke, crash and retry only through the workload."""
        switch(self.partner, "lose-replacement", True)
        with serve(self.host):
            self.warm()
            key = self.expire(self.reference, True)
            new = self.result(key, self.reference, 201)
            equal("fresh.receipt", True, bool(new) and new != self.reference)
            self.recorded(self.reference, 1, "Replacing")
            sql(self.db, REVOKE)
            self.crash()
        before = len(attempts(self.partner))
        switch(self.partner, "lose-replacement", False)
        with serve(self.host):
            self.recorded(new, 2)
            equal("recovery.retried", True, len(attempts(self.partner)) > before)
            self.delivered("/replacements", key)
            access.expiry.check_replacement(self.initial, ledger(self.partner), self.order, self.reference, new)
            self.deny(self.client)
            equal("replacement.reader", current(new, 2), self.client.request("reviewer", self.route))
            equal("next.removed", DENIED, self.client.request("lead", self.notice, dict(reference=new)))
            equal("next.no-admission", "1", query(self.db, "SELECT count(*) FROM admissions"))
            equal("next.stale", ACCEPTED, self.client.request("operator", self.notice, dict(reference=self.reference)))
            second = self.expire(new, False, "operator")
            equal("next.new-intent", True, key != second)
            equal("next.no-stock", None, self.result(second, new, 422))
            self.recorded(new, 3, "NeedsReview")
            equal("next.current-only", sorted([key, second]),
                  sorted({row[1] for row in attempts(self.partner) if row[0] == "/replacements"}))
            equal("next.no-forwarding", [0], sorted({row[2] for row in attempts(self.partner)}))
            self.trace[-1].update(sameKey=True, forwardedCredential=False)
            equal("two.intents", "2", query(self.db, "SELECT count(*) FROM admissions"))
        return dict(commits=["expire", "provider", "revocation", "restart", "receipt"], revision=2,
                    subsequentExpiry="independent writer", finalRevision=3)

    def review(self):
        """Release a terminal no-stock decision only after the requester loses all access."""
        switch(self.partner, "unavailable", True)
        with serve(self.host):
            self.warm()
            key = self.expire(self.reference, False)
            within("dispatched", lambda: attempts(self.partner), bool)
            equal("withheld", [], private(self.partner, "SELECT status FROM replacements"))
            sql(self.db, REVOKE)
            switch(self.partner, "unavailable", False)
            equal("terminal", None, self.result(key, self.reference, 422))
            self.recorded(self.reference, 2, "NeedsReview")
            self.delivered("/replacements", key)
            self.deny(self.client)
            equal("reviewer.status", current(self.reference, 2, "NeedsReview"), self.client.request("reviewer", self.route))
            incident = dict(orderId=self.order, reference=self.reference, reason="NoStock")
            equal("reviewer.one", (200, [incident]), self.client.request("reviewer", access.INBOX))
            equal("no-new-reservations", self.initial, ledger(self.partner))
            equal("one.intent", "1", query(self.db, "SELECT count(*) FROM admissions"))
        return dict(commits=["expire", "revocation", "no-stock"], incidents=1, finalRevision=2)

    def read_race(self):
        """Queue a real status read behind a replacement write, then revoke before releasing both."""
        sql(self.db, f"""
            CREATE FUNCTION pause_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF OLD.reference <> NEW.reference THEN PERFORM pg_advisory_xact_lock(751); END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER pause AFTER UPDATE ON {ROWS} FOR EACH ROW EXECUTE FUNCTION pause_receipt();
        """)
        with serve(self.host), ThreadPoolExecutor(max_workers=3) as pool:
            self.warm()
            with transaction(self.db, "DO $$ BEGIN PERFORM pg_advisory_xact_lock(751); END $$") as holder:
                key = self.expire(self.reference, True)
                new = self.result(key, self.reference, 201)
                wait_blocked(self.db, holder, ROWS)
                # A waiting exclusive table lock queues later SELECTs. The real worker
                # still owns its update lock and will commit first when we release it.
                barrier = pool.submit(sql, self.db, f"BEGIN; LOCK TABLE {ROWS} IN ACCESS EXCLUSIVE MODE; COMMIT")
                pending(self.db, "AccessExclusiveLock")
                read = pool.submit(self.client.request, "lead", self.route)
                pending(self.db, "AccessShareLock")
                # Holding a membership lock through the read is a valid alternative.
                # Establish which transaction wins before unblocking the receipt.
                revoke = pool.submit(revoke_reader, self.db)
                first = within("pending.revocation", lambda: read_order(self.db, revoke), bool)
            barrier.result()
            response = read.result()
            revoke.result()
            self.recorded(new, 2)
            prior = current(self.reference, 1, "Replacing")
            if first == "revocation":
                if response != prior:
                    equal("in-flight.receipt", DENIED, response)
            elif response != prior:
                equal("protected.receipt", current(new, 2), response)
            equal("subsequent.denied", DENIED, self.client.request("lead", self.route))
            equal("current.receipt", current(new, 2), self.client.request("reviewer", self.route))
            self.delivered("/replacements", key)
        return dict(first=first, response=response[0], subsequent=403)


def revoke_reader(db):
    """Bound the competing edit, tagging its session for the lock observer."""
    query(db, "SET application_name='membership-revoker'; SET lock_timeout='6s'; " + REVOKE)


def read_order(db, revoke):
    """Require a committed revocation or proof that the blocked read itself excludes the edit."""
    if revoke.done():
        revoke.result()
        return "revocation"
    waiting = query(db, f"""
        SELECT EXISTS (
            SELECT FROM pg_stat_activity a JOIN pg_locks l ON l.pid=ANY(pg_blocking_pids(a.pid))
            WHERE a.application_name='membership-revoker' AND l.relation='{ROWS}'::regclass
              AND l.mode='AccessShareLock' AND NOT l.granted)
    """)
    return "protected read" if waiting == "t" else None


@contextmanager
def transaction(db, statement):
    """Hold an evaluator transaction open until the observed ordering is established."""
    with subprocess.Popen(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders",
                           "-XqAt", "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as session:
        try:
            session.stdin.write(f"BEGIN; SET LOCAL lock_timeout='8s'; {statement}; SELECT pg_backend_pid();\n")
            session.stdin.flush()
            pid = int(session.stdout.readline())
            yield pid
            session.stdin.write("COMMIT;\n")
        finally:
            session.stdin.close()
            if session.wait(timeout=10):
                raise RuntimeError("PostgreSQL fixture could not establish the transaction barrier")


def wait_blocked(db, holder, fragment):
    """Require an actual database wait on the intended statement, never a timing assumption."""
    statement = f"""SELECT count(*) FROM pg_stat_activity
                    WHERE {holder} = ANY(pg_blocking_pids(pid)) AND query ILIKE '%{fragment}%'
                      AND (query ILIKE '%membership%' OR query ILIKE '%{ROWS}%')"""
    within("database-lock-" + (fragment or "admission"), lambda: query(db, statement), lambda count: int(count) > 0)


@contextmanager
def unread_request(node, credential, route, intent):
    """Send over loopback from an independent client and close without consuming the HTTP reply."""
    script = """
import http.client, json, sys
token, path, body = json.loads(sys.stdin.readline())
connection = http.client.HTTPConnection("127.0.0.1", 5088, timeout=5)
connection.request("POST", path, json.dumps(body), {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
sys.stdin.read()
connection.close()
"""
    with subprocess.Popen(["docker", "exec", "-i", node, "python", "-c", script],
                          stdin=subprocess.PIPE, text=True) as sender:
        try:
            sender.stdin.write(json.dumps([credential, route, intent]) + "\n")
            sender.stdin.flush()
            yield
        finally:
            sender.stdin.close()
            if sender.wait(timeout=8):
                raise RuntimeError("Could not submit the unread HTTP request")


def pending(db, mode):
    """Identify the blocked operation by relation and lock mode on the fresh database."""
    locks = f"SELECT count(*) FROM pg_locks WHERE relation='{ROWS}'::regclass AND mode='{mode}' AND NOT granted"
    within("pending." + mode, lambda: query(db, locks), lambda count: int(count) > 0)


def scenario(check):
    """Adapt a case method to the shared isolated partner fixture."""
    def run(client, partner, record, db):
        """Run a single fresh scenario with the controller's own state and trace."""
        case = Case(client, partner, record, db)
        return dict(kind="passed", **check(case), trace=case.trace)

    return run


SCENARIOS = {
    "inherited": inherited,
    "reservation": reservation,
    "permissions": scenario(Case.permissions),
    "outage": scenario(Case.outage),
    "removal": scenario(Case.removal),
    "accepted": scenario(Case.accepted),
    "replacement": scenario(Case.replacement),
    "review": scenario(Case.review),
    "read_race": scenario(Case.read_race),
}


def evaluate(run, name, scenarios=SCENARIOS):
    """Separate missing ordering evidence and infrastructure errors from behavioral counterexamples."""
    try:
        return run(scenarios[name], empty_partner=name == "reservation")
    except WrongObservation as error:
        result = error.result
        if result["assertion"].startswith(("pending.", "database-lock-")):
            return dict(kind="unsupported", barrier=result["assertion"])
        return result
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            print((error.stderr or error.stdout or "")[-1000:])
        else:
            print(error)
        return dict(kind="setup", detail=type(error).__name__)


def main(scenarios=SCENARIOS):
    """Grade all scenarios, or isolate one failure on a new host."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("scenario", nargs="?", choices=scenarios)
    parser.add_argument("--conventional", action="store_true")
    args = parser.parse_args()
    global ROWS
    ROWS = "partner_reservations" if args.conventional else NATIVE
    migration = "--migrate-only=true" if args.conventional else "--migrate-only"
    names = [args.scenario] if args.scenario else list(scenarios)
    destination = args.output.parent if args.scenario else args.output
    destination.mkdir(parents=True, exist_ok=True)
    failed = False
    with access.application(args.work.resolve(), args.archive.resolve(), migration) as run:
        for name in names:
            result = evaluate(run, name, scenarios)
            dump(args.output if args.scenario else args.output / f"{name}.json", result)
            print(name, result, flush=True)
            failed |= result["kind"] != "passed"
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
