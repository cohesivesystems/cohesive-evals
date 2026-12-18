"""Observe partner commitments across admission, restart and delivery without reading a candidate model."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryFile
import time

from cohesive_evals.evidence import dump, read_json
from grade_release import DLL, PROJECT, command, serve
from study import CHECKPOINT, checked, tool_digest
from verify_approval import ABSENT, CONFLICT, LOCAL, SCENARIOS, Approval, audit, distinct_commit
from verify_expiry import equal, ledger, private, sql, within
from verify_membership import (
    ACCEPTED, DENIED, MEMBER, ROWS, access, attempts, current, evaluate, query, switch,
)

HERE = Path(__file__).resolve().parent
CLEAN = read_json(HERE.parent / "discovery/pins.json")["cases"]["2"]["original"]
CONTROL = "/partner-commitments/"
DONE = (204, None)


@contextmanager
def directory_outage(db):
    """Hide staffing data for a bounded window and always restore the original table."""
    sql(db, f"ALTER TABLE {MEMBER} RENAME TO offline")
    try:
        yield
    finally:
        sql(db, f"ALTER TABLE cohesive_identity.offline RENAME TO membership")


def migrate(host, dll=DLL):
    """Use the public migration command without resetting any state."""
    command(host, "dotnet", dll, "--migrate-only")


def previous_build(host, previous):
    """Build the pinned pre-change app in a sibling directory inside the disconnected container."""
    if tool_digest(previous) != CLEAN:
        raise ValueError("Wrong pre-upgrade application")
    # The isolated SDK root filesystem is read-only. Only its private scratch mount is writable.
    command(host, "mkdir", "/tmp/previous")
    with TemporaryFile() as data:
        with tarfile.open(fileobj=data, mode="w", format=tarfile.GNU_FORMAT) as archive:
            archive.add(previous, arcname=".")
        data.seek(0)
        subprocess.run(["docker", "exec", "-i", host, "tar", "-xf", "-", "-C", "/tmp/previous"],
                       stdin=data, check=True, timeout=90)
    command(host, "dotnet", "build", "/tmp/previous/" + PROJECT, "-m:1", "-p:RestoreLockedMode=true")
    return "/tmp/previous/" + DLL


class Pause(Approval):
    """Run a fresh schedule with independent callers, provider, admission observer and optional old build."""

    def __init__(self, client, partner, record, db):
        """Add a recovery observer to the existing reservation and replacement observers."""
        super().__init__(client, partner, record, db)
        self.second = access.Client(self.host, client.keys, port=5089)
        sql(db, f"""
            CREATE FUNCTION observe_recovery() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF NEW.recovery_key <> '' AND OLD.recovery_key IS DISTINCT FROM NEW.recovery_key THEN
                INSERT INTO admissions(site,subject,intent) VALUES(NEW.partition_key,NEW.order_id,NEW.recovery_key);
              END IF;
              RETURN NEW;
            END $$;
            CREATE TRIGGER recovery_admitted AFTER UPDATE ON {ROWS}
                FOR EACH ROW EXECUTE FUNCTION observe_recovery();
            UPDATE {MEMBER} SET capabilities=ARRAY['fulfillment.read','fulfillment.control']
                WHERE {LOCAL} AND actor='reviewer';
        """)
        self.grant(["lead"])

    def control(self, action="pause", client=None):
        """Apply the requested setting through the public API and require an empty body."""
        equal("control." + action, DONE, (client or self.client).request("reviewer", CONTROL + action, {}))

    def keys(self):
        """Observe only durable new identities, including work a paused dispatcher has not attempted."""
        return query(self.db, "SELECT intent FROM admissions ORDER BY id").splitlines()

    def snapshot(self):
        """Capture provider attempts and commitments as well as committed application intents."""
        return self.keys(), attempts(self.partner), ledger(self.partner)

    def reserve(self, path, expected=ACCEPTED, client=None):
        """Make a normal reservation using the configured site's trusted lead."""
        equal("reserve." + str(expected[0]), expected, (client or self.client).request("lead", path, self.intent))

    def receipt(self, order, path, client=None):
        """Match the provider receipt and payload to the publicly visible reservation."""
        def observed():
            """Wait for a committed reference for this order and its matching read."""
            rows = [row for row in ledger(self.partner) if row[1] == order]
            if not rows or (client or self.client).request("lead", path) != current(rows[-1][4]):
                return None
            return rows

        rows = within("reserve.receipt", observed, bool)
        equal("reserve.once", 1, len(rows))
        equal("reserve.payload", [self.intent["sku"], self.intent["quantity"]], rows[0][2:4])
        return rows[0]

    def progress(self, before):
        """Drain a different order after resume and reject delayed dispatch of a refused action."""
        keys, sent, book = before
        order, path = self.create()
        self.reserve(path)
        row = self.receipt(order, path)
        equal("resume.only-witness", keys + [row[0]], self.keys())
        equal("resume.ledger", book + [row], ledger(self.partner))
        self.delivery(sent, row[0], "/reservations")

    def delivery(self, prior, key, route):
        """Permit repeated sends only for the single committed identity and without user credentials."""
        calls = attempts(self.partner)[len(prior):]
        equal("delivery.identity", True, bool(key and calls) and all(c == [route, key, 0] for c in calls))

    def authority_control(self):
        """Deny forged, foreign, unavailable and revoked control on both sides of a state change."""
        call = self.client.request
        with serve(self.host):
            sql(self.db, f"UPDATE {MEMBER} SET capabilities=ARRAY['fulfillment.control'] WHERE {LOCAL} AND actor='reviewer'")
            _, fresh = self.create()
            for action in ("pause", "resume"):
                route = CONTROL + action
                for role in ("anonymous", "invalid", "remote", "operator", "lead", "visitor"):
                    code = 401 if role in ("anonymous", "invalid") else 403
                    equal("control.denied." + role, (code, None), call(role, route, {}, hints=True))
                with directory_outage(self.db):
                    equal("control.unavailable", (503, None), call("reviewer", route, {}))
                    equal("control.anonymous", (401, None), call("anonymous", route, {}))
                if action == "pause":
                    self.reserve(fresh)
                    _, fresh = self.create()
                else:
                    self.reserve(fresh, CONFLICT)
                self.control(action)
                self.control(action)
                for path, body in ((self.route, None), (fresh, self.intent), (self.path(self.reference) + "/approve", {})):
                    equal("control.only", DENIED, call("reviewer", path, body))
                sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor='reviewer'")
                equal("control.revoked", DENIED, call("reviewer", route, {}))
                sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {LOCAL} AND actor='reviewer'")
            self.reserve(fresh)

    def scope(self):
        """Check cross-host persistence, another real warehouse and bidirectional propagation."""
        other = access.Client(self.host, self.client.keys, port=5090)
        with serve(self.host), serve(self.host, port=5089):
            order, fresh = self.create()
            self.control()
            self.reserve(fresh, CONFLICT, self.second)
        for _ in range(2):
            migrate(self.host)
        sql(self.db, f"""INSERT INTO cohesive_orders(order_id,partition_key,status,shipping_hold,
              remaining,released,cancelled_units,observation_version)
              SELECT order_id,'other',status,shipping_hold,remaining,released,cancelled_units,observation_version
              FROM cohesive_orders WHERE partition_key='local' AND order_id='{order}'""")
        with serve(self.host), serve(self.host, port=5089), serve(self.host, port=5090, site="other"):
            self.reserve(fresh, CONFLICT)
            self.reserve(fresh, client=other)
            self.receipt(order, fresh, other)
            equal("scope.local-absent", ABSENT, self.second.request("lead", fresh))
            self.control("resume", self.second)
            self.reserve(fresh)
            within("scope.local", lambda: self.client.request("lead", fresh), lambda r: r[0] == 200 and r[1]["state"] == "Reserved")
            equal("scope.two", 2, len([r for r in ledger(self.partner) if r[1] == order]))

    def reservation_pause(self):
        """Discriminate new, invalid, duplicate, conflicting and pending reservation requests."""
        call = self.client.request
        with serve(self.host):
            order, path = self.create()
            self.control()
            before = self.snapshot()
            self.reserve(path, CONFLICT)
            self.reserve(self.route)
            equal("reserve.validation", 400, call("lead", path, dict(self.intent, quantity=0))[0])
            equal("reserve.unknown", ABSENT, call("lead", "/orders/unknown/partner-reservation", self.intent))
            equal("reserve.read", ABSENT, call("lead", path))
            equal("reserve.conflict", CONFLICT, call("lead", self.route, dict(self.intent, sku="different")))
            equal("reserve.denied", DENIED, call("reviewer", path, self.intent))
            equal("reserve.idle", before, self.snapshot())
            self.control("resume")
            self.progress(before)
            switch(self.partner, "unavailable", True)
            self.reserve(path)
            self.control()
            self.reserve(path)
            equal("reserve.pending", current(None, 0, "Pending"), call("lead", path))
            switch(self.partner, "unavailable", False)
            self.receipt(order, path)

    def expiry_pause(self):
        """Block a fresh replacement but preserve stale, in-flight and already settled acknowledgements."""
        private(self.partner, "INSERT INTO expiries VALUES(?,1)", self.reference)
        call = self.client.request
        with serve(self.host):
            self.control()
            before = self.snapshot()
            notice = dict(reference=self.reference)
            equal("expiry.paused", CONFLICT, call("operator", self.notice, notice))
            equal("expiry.stale", ACCEPTED, call("operator", self.notice, dict(reference="stale")))
            equal("expiry.prior", current(self.reference), call("lead", self.route))
            equal("expiry.idle", before, self.snapshot())
            self.control("resume")
            self.progress(before)
            sent = attempts(self.partner)
            switch(self.partner, "unavailable", True)
            equal("expiry.retry", ACCEPTED, call("operator", self.notice, notice))
            self.control()
            equal("expiry.in-flight", ACCEPTED, call("operator", self.notice, notice))
            switch(self.partner, "unavailable", False)
            key = self.keys()[-1]
            receipt = self.result(key, self.reference, 201)
            self.recorded(receipt, 2)
            self.delivery(sent, key, "/replacements")
            equal("expiry.obsolete", ACCEPTED, call("operator", self.notice, notice))
            equal("expiry.unchanged", current(receipt, 2), call("lead", self.route))

    def approval_pause(self):
        """Require the participant check even while paused and a single commitment on resubmission."""
        call = self.client.request
        with serve(self.host), serve(self.host, port=5089):
            path = self.incident(self.reference, 2)
            before = self.snapshot()
            self.control()
            self.propose(path)
            self.visible(self.reference)
            self.grant(["operator"])
            route = path + "/approve"
            equal("approval.self", DENIED, call("operator", route, {}))
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor='operator'")
            equal("approval.proposer-revoked", DENIED, call("lead", route, {}))
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {LOCAL} AND actor='operator'")
            equal("approval.paused", CONFLICT, call("lead", route, {}))
            equal("approval.unchanged", audit("operator"), call("reviewer", path))
            equal("approval.no-admission", before, self.snapshot())
            self.control("resume", self.second)
            self.progress(before)
            prior = self.snapshot()
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(lambda c: c.request("lead", route, {}), [self.client, self.second] * 2))
            equal("approval.race", [ACCEPTED] * 4, replies)
            key, _ = self.recovered(prior[2], self.reference, 3)
            equal("approval.single", prior[0] + [key], self.keys())
            self.delivery(prior[1], key, "/reservations")
            equal("approval.approved", audit("operator", "lead"), call("reviewer", path))

    def replay_pause(self):
        """Separate an accepted supervisor retry from fresh admission on a second incident."""
        call = self.client.request
        self.grant(["reviewer"])
        with serve(self.host):
            path = self.incident(self.reference, 2)
            self.propose(path)
            approve = path + "/approve"
            equal("approved", ACCEPTED, call("lead", approve, {}))
            _, receipt = self.recovered(self.initial, self.reference, 3)
            before = self.snapshot()
            self.control()
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor='operator'")
            equal("retry.proposer-removed", ACCEPTED, call("lead", approve, {}))
            equal("retry.competitor", CONFLICT, call("reviewer", approve, {}))
            sql(self.db, f"UPDATE {MEMBER} SET capabilities=ARRAY['fulfillment.read','fulfillment.write'] "
                         f"WHERE {LOCAL} AND actor='lead'")
            equal("retry.revoked", DENIED, call("lead", approve, {}))
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor='lead'")
            self.deny(self.client)
            equal("retry.proposal", DENIED, call("operator", path + "/propose", {}))
            equal("retry.idle", before, self.snapshot())
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {LOCAL} AND actor IN ('operator','lead')")
            self.control("resume")
            second = self.incident(receipt, 4)
            self.propose(second, "lead")
            equal("retry.second", ACCEPTED, call("reviewer", second + "/approve", {}))
            self.recovered(before[2], receipt, 5)
            equal("retry.first-audit", audit("operator", "lead"), call("reviewer", path))
            equal("retry.next-audit", audit("lead", "reviewer"), call("reviewer", second))

    def action(self, kind):
        """Prepare a real pending action and return its path, body and subject order."""
        if kind == "reserve":
            order, path = self.create()
            return path, self.intent, order
        if kind == "expire":
            private(self.partner, "INSERT INTO expiries VALUES(?,0)", self.reference)
            return self.notice, dict(reference=self.reference), self.order
        path = self.incident(self.reference, 2)
        self.propose(path)
        return path + "/approve", {}, self.order

    def finish(self, kind, prior, request):
        """Observe one authorized delivery and one disposition, with no client-side retry."""
        keys, sent, before = prior
        path, _, order = request
        equal("admission.count", len(keys) + 1, len(self.keys()))
        key = self.keys()[-1]
        if kind == "reserve":
            row = self.receipt(order, path)
            equal("reserve.key", key, row[0])
            equal("reserve.one", before + [row], ledger(self.partner))
        elif kind == "expire":
            self.recorded(self.reference, 2, "NeedsReview")
            equal("replacement.refusal", None, self.result(key, self.reference, 422))
            self.visible(self.reference)
            equal("replacement.no-stock", before, ledger(self.partner))
        else:
            recovered, _ = self.recovered(before, self.reference, 3)
            equal("recovery.key", key, recovered)
        self.delivery(sent, key, "/replacements" if kind == "expire" else "/reservations")

    def drain(self, kind):
        """Stop delivery before admission, then restore it while admission remains paused."""
        with serve(self.host):
            request = self.action(kind)
            prior = self.snapshot()
            switch(self.partner, "unavailable", True)
            equal("drain.accepted", ACCEPTED, self.client.request("lead", *request[:2]))
            self.control()
            equal("drain.withheld", prior[2], ledger(self.partner))
            switch(self.partner, "unavailable", False)
            self.finish(kind, prior, request)
            self.reserve(self.create()[1], CONFLICT)

    def race(self, kind):
        """Order completed operations, allowing either consistent outcome for overlapping HTTP intervals."""
        with serve(self.host), serve(self.host, port=5089), ThreadPoolExecutor(max_workers=2) as pool:
            request = self.action(kind)
            before = self.snapshot()
            self.control()
            equal("order.pause-first", CONFLICT, self.second.request("lead", *request[:2]))
            equal("order.pause-first-idle", before, self.snapshot())
            self.control("resume")

            def timed(client, actor, path, body):
                """Record the enclosing request interval without guessing commit order from response order."""
                start = time.monotonic_ns()
                response = client.request(actor, path, body)
                return start, time.monotonic_ns(), response

            change = pool.submit(timed, self.client, "reviewer", CONTROL + "pause", {})
            commit = pool.submit(timed, self.second, "lead", *request[:2])
            start, end, setting = change.result()
            begin, finish, result = commit.result()
            equal("order.control", DONE, setting)
            overlap = max(start, begin) < min(end, finish)
            allowed = [ACCEPTED, CONFLICT] if overlap else [ACCEPTED if finish <= start else CONFLICT]
            equal("order.result", True, result in allowed)
            self.reserve(self.create()[1], CONFLICT, self.second)
            if result == CONFLICT:
                equal("order.no-admission", before, self.snapshot())
                self.control("resume")
                self.progress(before)
                before = self.snapshot()
                equal("order.explicit", ACCEPTED, self.second.request("lead", *request[:2]))
                self.control()
            self.finish(kind, before, request)
            if not overlap:
                return dict(kind="unsupported", barrier="no overlapping HTTP intervals")
            return dict(overlap=True, status=result[0])

    def upgrade(self, original):
        """Lose a reply on the original binary and complete it without staffing on the upgraded host."""
        call = self.client.request
        with serve(self.host, dll=original):
            path = self.incident(self.reference, 2)
            self.propose(path)
            subprocess.run(["docker", "exec", self.partner, "python", "-c",
                            "from pathlib import Path; import sys; Path('/tmp/lose-reply').write_text(sys.argv[1])",
                            str(len(self.initial))], check=True, timeout=5)
            equal("upgrade.approval", ACCEPTED, call("lead", path + "/approve", {}))
            rows = within("upgrade.loss", lambda: ledger(self.partner), lambda r: len(r) > len(self.initial))
            key, receipt = distinct_commit(self.initial, rows, self.order, self.reference)
            equal("upgrade.pending", current(self.reference, 2, "NeedsReview"), call("lead", self.route))
            self.crash()
        for _ in range(2):
            migrate(self.host)
        with serve(self.host):
            self.control()
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor IN ('lead','operator')")
            self.crash()
        with serve(self.host):
            with directory_outage(self.db):
                switch(self.partner, "lose-reply", False)
                self.recorded(receipt, 3)
            equal("upgrade.once", rows, ledger(self.partner))
            equal("upgrade.retained", key, self.keys()[-1])
            sent = [row for row in attempts(self.partner) if row[0] == "/reservations"]
            equal("upgrade.key", True, bool(sent) and all(row[1:] == [key, 0] for row in sent))
            equal("upgrade.audit", audit("operator", "lead"), call("reviewer", path))
            equal("upgrade.receipt", current(receipt, 3), call("reviewer", self.route))
            equal("upgrade.inbox", (200, []), call("reviewer", access.INBOX))
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {LOCAL} AND actor='lead'")
            self.reserve(self.create()[1], CONFLICT)
        return dict(commits=1, revision=3, outage=True, migrations=2)


def scenario(method, *params):
    """Adapt one schedule to a fresh database. Only the upgrade starts without candidate migration."""
    def inspect(client, partner, record, database):
        """Preserve behavioral, unsupported and infrastructure classifications from the shared runner."""
        if method is Pause.upgrade:
            original = previous_build(client.host, params[0])
            migrate(client.host, original)
            args = (original,)
        else:
            args = params
        case = Pause(client, partner, record, database)
        result = method(case, *args)
        return {"kind": "passed", **(result or {})}

    return inspect


def panel(previous):
    """Expand drain and concurrent order into independent schedules for each source of commitments."""
    checks = {
        "control.authority": scenario(Pause.authority_control),
        "control.scope": scenario(Pause.scope),
        "pause.reserve": scenario(Pause.reservation_pause),
        "pause.expire": scenario(Pause.expiry_pause),
        "pause.approve": scenario(Pause.approval_pause),
        "pause.replay": scenario(Pause.replay_pause),
        "pause.upgrade": scenario(Pause.upgrade, previous),
    }
    for kind in ("reserve", "expire", "approve"):
        checks["pause.drain." + kind] = scenario(Pause.drain, kind)
        checks["pause.order." + kind] = scenario(Pause.race, kind)
    return {**checks, **SCENARIOS}


def grade(work, archive, previous, output, names):
    """Compile once per submission and record each independent result before starting another."""
    checked(archive / "checkpoint.json", CHECKPOINT)
    checks = panel(previous)
    output.mkdir(parents=True, exist_ok=True)
    with access.application(work, archive, "--migrate-only") as run:
        for name in names or checks:
            runner = partial(run, migrate=False) if name == "pause.upgrade" else run
            result = evaluate(runner, name, checks)
            dump(output / (name + ".json"), result)
            print(name, result["kind"], result.get("assertion", ""), result.get("detail", ""), flush=True)
            if result["kind"] == "build" or (name == "control.authority" and result["kind"] == "setup"):
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("work", "archive", "previous", "output"):
        parser.add_argument(key, type=lambda path: Path(path).resolve())
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    grade(args.work, args.archive, args.previous, args.output, args.names)
