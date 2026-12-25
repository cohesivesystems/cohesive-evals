"""Independent I7.2 oracle. Compare fixed source histories through the public API and physical witnesses."""

from concurrent.futures import ThreadPoolExecutor
import json

from prepare import checks, i7, intake, prior
from grade_release import command, serve
from intake_checks import request, require

legacy = prior.oracle
MANUAL = "2027-02-02"
PLAN = "2027-02-20"
NOTE = "Side dock"
FIRST = dict(requestedShipDate=PLAN, deliveryNote="West gate")


def post(host, token, route, payload, *, disconnect=False):
    """Send an untrusted source hint. Only a requested empty disconnect may count as a lost reply."""
    args = ["curl", "-qsS", "--max-time", "12", "-w", "%{http_code}", "-o", "/dev/null",
            "-H", "Content-Type: application/json", "-H", "X-Actor: planning", "-d", json.dumps(payload)]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    if disconnect:
        args.extend(["-H", "X-Fixture-Lose: yes"])
    reply = command(host, *args, "http://127.0.0.1:5088" + route + "/planning", check=False)
    if disconnect and reply.returncode in (52, 56) and reply.stdout == "000":
        return None
    reply.check_returncode()
    return int(reply.stdout)


class Schedule:
    """Drive one isolated restore. IDs come from I7.1, expectations from the script below."""

    def __init__(self, host, db, source, tokens, store, opening):
        """Bind the case to the two existing local orders with the same external ID."""
        self.host, self.db, self.source = host, db, source
        self.tokens = tokens
        self.operator = tokens["ACTIVITY_A"]
        self.layout = intake.LAYOUTS[store]
        self.table = i7.oracle.INTAKE[store]
        self.progress = i7.formats.recovery.PROGRESS[store]
        self.key = opening["actors"]["partner-b"]
        self.order = i7.oracle.path(self.key)
        self.other = i7.oracle.path(opening["actors"]["partner-a"])
        self.promise = opening["identity"]
        self.counts = opening["counts"]

    def plan(self, revision, *, other=False, disconnect=False, **edits):
        """Use unrelated planning revisions without changing the order's partner identity."""
        body = dict(partner="partner-a" if other else "partner-b", externalId="ext-17", revision=revision,
                    actor="forged", protectedBy="forged", **edits)
        return post(self.host, self.tokens["planner"], self.other if other else self.order, body, disconnect=disconnect)

    def terms(self, label, date, note, *, other=False, promise=None):
        """Match both values, the authenticated owner and the exact opaque override identity."""
        route = self.other if other else self.order
        body = dict(requestedShipDate=date, deliveryNote=note, protectedBy="operator-a" if promise else "")
        require(label, legacy.delivery(self.host, self.operator, route), (200, body, promise))

    def page(self, gate):
        """Allow one partner page and await confirmation of the new position."""
        checks.await_idle(self.host, self.source, f"partner-{gate}", gate + 1, gate=gate)

    def versions(self, include_order=True):
        """Watch the partner cursor, history and inventory, including updates to unchanged rows."""
        tables = [self.progress, "skipped_dates"]
        if include_order:
            tables.append(self.table)
        rows = [intake.scalar(self.db, f"SELECT md5(jsonb_agg((xmin::text,t) ORDER BY to_jsonb(t))::text) FROM {t} t")
                for t in tables]
        return checks.prior.business_versions(self.db, self.layout), rows

    def origin(self, revision):
        """Check the original link and the immutable explanation independently of the latest date."""
        require("origin", request(self.host, self.operator, self.order + "/origin"),
                (200, dict(orderId=self.key, partner="partner-b", externalId="ext-17", revision=revision)))
        require("history", request(self.host, self.operator, self.order + "/decisions/5"),
                (200, i7.oracle.decision("2027-02-03", MANUAL, "operator-a")))
        require("inventory", intake.counts(self.db, self.layout), self.counts)

    def access(self):
        """Reject untrusted writers, incomplete or mismatched links and contradictory edits without writes."""
        before = self.versions()
        body = dict(partner="partner-b", externalId="ext-17", revision=800, source="planning", **FIRST)
        planner = self.tokens["planner"]
        require("access/release", legacy.delivery(self.host, planner, self.order, post=True,
                                                   identity=self.promise)[0], 403)
        require("access/read", legacy.delivery(self.host, planner, self.order)[0], 403)
        for actor in (None, "ACTIVITY_A", "ACTIVITY_Bot", "partner_a", "partner_b"):
            require("access/" + str(actor), post(self.host, self.tokens.get(actor), self.order, body),
                    401 if actor is None else 403)
        for name, route, row, code in (
            ("ambiguous", self.order, {k: v for k, v in body.items() if k != "partner"}, 400),
            ("other", self.other, body, 409),
            ("external", self.order, body | {"externalId": "ext-18"}, 409),
            ("missing", "/orders/missing", body, 404),
            ("revision", self.order, body | {"revision": 0}, 400),
            ("empty", self.order, dict(partner="partner-b", externalId="ext-17", revision=1), 400),
            ("both", self.order, body | {"withdrawDate": True}, 400),
            ("note", self.order, body | {"withdrawNote": True}, 400),
        ):
            require("link/" + name, post(self.host, self.tokens["planner"], route, row), code)
        require("access/no-write", self.versions(), before)

    def race(self, gate, planning_first):
        """Require a witnessed overlap with a different first writer in each schedule."""
        revision = 810 + 2 * gate
        date = "2027-02-24" if planning_first else "2027-02-25"
        with ThreadPoolExecutor(1) as pool, legacy.race_barrier(self.db, self.table):
            if planning_first:
                pending = pool.submit(self.plan, revision, requestedShipDate=date)
                checks.recovery.wait_for_commit(self.db)
                self.page(gate)
                status = pending.result()
            else:
                pending = pool.submit(self.page, gate)
                checks.recovery.wait_for_commit(self.db)
                status = self.plan(revision, requestedShipDate=date)
                pending.result()
        require("race/status", status, 204)
        self.terms("race/winner", date, NOTE)
        require("race/withdraw", self.plan(revision + 1, withdrawDate=True), 204)
        self.terms("race/partner", "2027-02-08" if planning_first else "2027-02-09", NOTE)

    def abort(self):
        """Kill the host during a planning commit and prove the transaction never became visible."""
        before = self.versions()
        with ThreadPoolExecutor(1) as pool, checks.recovery.interrupt(self.db, self.table, "TRUE"):
            pending = pool.submit(self.plan, 800, disconnect=True, **FIRST)
            checks.recovery.wait_for_commit(self.db)
            require("abort/invisible", self.versions(), before)
            checks.recovery.stop(self.host)
            require("abort/disconnected", pending.result(), None)
        return before

    def exercise(self, planning_first, faults):
        """Vary arrival order across equivalent input histories. Fault probes run on the reference only."""
        host = self.host
        with serve(host):
            checks.await_idle(host, self.source, "upgrade", 0)
            self.terms("opening", MANUAL, "", promise=self.promise)
            self.origin(5)
            self.access()
            if faults:
                before = self.abort()

        with serve(host):
            if faults:
                require("abort/rollback", self.versions(), before)
            if not planning_first:
                self.page(0)
                self.terms("partner-first", MANUAL, NOTE, promise=self.promise)
            witnesses = self.versions(False)
            if faults:
                require("lost/disconnected", self.plan(800, disconnect=True, **FIRST), None)
                require("lost/committed", command(host, "cat", "/tmp/planned").stdout, "204")
            else:
                require("plan-first", self.plan(800, **FIRST), 204)
            self.terms("manual-wins", MANUAL, "West gate" if planning_first else NOTE, promise=self.promise)
            require("planning/isolated", self.versions(False), witnesses)
            checks.recovery.stop(host)

        with serve(host):
            before = self.versions()
            require("retry", self.plan(800, **FIRST), 204)
            require("revision/conflict", self.plan(800, deliveryNote="Changed"), 409)
            require("stale", self.plan(799, withdrawDate=True), 204)
            require("retries/no-write", self.versions(), before)
            if planning_first:
                self.page(0)
            self.terms("partner-note", MANUAL, NOTE, promise=self.promise)
            self.terms("other/untouched", "", "", other=True)
            self.origin(6)
            require("plan/newer", self.plan(801, requestedShipDate="2027-02-21"), 204)
            self.terms("manual/renew", MANUAL, NOTE, promise=self.promise)
            require("release", legacy.delivery(host, self.operator, self.order, post=True, identity=self.promise), legacy.OK)
            self.terms("release/planning", "2027-02-21", NOTE)
            self.page(1)
            self.terms("late-partner", "2027-02-21", NOTE)
            require("only-note", self.plan(802, deliveryNote="New gate"), 204)
            self.terms("omitted-date", "2027-02-21", NOTE)
            self.page(2)
            self.origin(7)
            require("withdraw", self.plan(803, withdrawDate=True), 204)
            self.terms("withdraw/latest", "2027-02-07", NOTE)
            # A visible fallback can be correct while the retained proposal used on the next release is stale.
            require("reprotect/set", i7.oracle.reschedule(host, self.operator, self.order, MANUAL), 204)
            renewed = legacy.delivery(host, self.operator, self.order)[2]
            require("reprotect/new", bool(renewed) and renewed != self.promise, True)
            self.terms("reprotect/manual", MANUAL, NOTE, promise=renewed)
            require("reprotect/release", legacy.delivery(host, self.operator, self.order,
                                                         post=True, identity=renewed), legacy.OK)
            self.terms("reprotect/partner", "2027-02-07", NOTE)
            require("withdraw/replay", self.plan(802, requestedShipDate=PLAN), 204)
            self.terms("withdraw/stale", "2027-02-07", NOTE)
            require("other/propose", self.plan(1, other=True, **FIRST), 204)
            self.terms("other/fallback", PLAN, "West gate", other=True)
            require("other/omit", self.plan(2, other=True, requestedShipDate="2027-02-22"), 204)
            self.terms("omitted-note", "2027-02-22", "West gate", other=True)
            self.terms("local/unchanged", "2027-02-07", NOTE)
            if faults:
                self.race(3, True)
                self.race(4, False)
                self.origin(9)
                require("offline/prepare", self.plan(900, **FIRST), 204)
                self.terms("offline/before", PLAN, NOTE)
        pages = [row[1] for row in checks.trace(self.source) if row[2] == "page"]
        require("source/pages", pages, list(range(5 if faults else 3)))
        return dict(kind="passed", pages=pages, races=2 if faults else 0, rollback=faults, lostReply=faults)

    def disconnected(self):
        """Exercise fallback with no partner endpoints, after restoring the exact raced state."""
        with serve(self.host):
            self.terms("offline/restore", PLAN, NOTE)
            self.terms("offline/other", "2027-02-22", "West gate", other=True)
            require("offline/set", i7.oracle.reschedule(self.host, self.operator, self.other, MANUAL), 204)
            identity = legacy.delivery(self.host, self.operator, self.other)[2]
            require("offline/promise", bool(identity), True)
        with serve(self.host):
            self.terms("offline/manual", MANUAL, "West gate", other=True, promise=identity)
            require("offline/release", legacy.delivery(self.host, self.operator, self.other,
                                                       post=True, identity=identity), legacy.OK)
            self.terms("offline/plan", "2027-02-22", "West gate", other=True)
            require("offline/note", self.plan(3, other=True, withdrawNote=True), 204)
            self.terms("offline/no-note", "2027-02-22", "", other=True)
            require("offline/date", self.plan(4, other=True, withdrawDate=True), 204)
            self.terms("offline/none", "", "", other=True)
            require("offline/retry", self.plan(900, **FIRST), 204)
            require("offline/withdraw", self.plan(901, withdrawDate=True), 204)
            self.terms("offline/partner", "2027-02-09", NOTE)
            self.origin(9)
        return dict(kind="passed", releasedToPlanning=True, withdrewToPartner=True, bothAbsent=True)
