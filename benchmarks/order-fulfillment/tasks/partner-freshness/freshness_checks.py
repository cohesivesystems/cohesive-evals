"""Independent service-class and date eligibility checks on two real I7.3 orders."""

import json

from prepare_freshness import i7, intake, previous, serve
from grade_release import command
from intake_checks import request, require
from prepare_history import release

old = previous.oracle
START = 1_800_000_000
END = 1_800_086_400
PROPOSAL = old.candidate("planning", "2027-02-16", 905)
FRESH = old.candidate("planning", "2027-02-18", 908)
TWELVE = old.candidate("partner", "2027-02-12", 12)
NOTES = [old.NOTES[0], old.candidate("planning", "North", 906)]
MANUAL = old.candidate("operator", "2027-02-25", actor="operator-a")


def classified(revision, now, dates, notes, reason):
    """Format the expected wire answer from explicitly ranked facts, including any exclusion."""
    result = old.expected(revision, dates, notes)
    result["evaluatedAt"] = now
    result["date"]["rule"] = "date/v2"
    if reason:
        result["date"]["excluded"] = [dict(source="planning", reason=reason)]
    return result


class Freshness(old.History):
    """Exercise both readers with one isolated clock. No wall-time sleeps affect eligibility."""

    def clock(self, instant):
        """Advance or freeze the application's trusted time without changing any order data."""
        command(self.host, "sh", "-c", 'printf "%s" "$1" > /tmp/clock', "fixture", str(instant))
        self.instant = instant

    def classify(self, service, *, other=False, actor="ACTIVITY_A", missing=False):
        """Submit an authenticated console edit and read only its public HTTP status."""
        route = self.other if other else self.order
        if missing:
            route = "/orders/missing"
        args = ["curl", "-qsS", "--max-time", "10", "-o", "/dev/null", "-w", "%{http_code}",
                "-H", "Content-Type: application/json", "-d", json.dumps(dict(serviceClass=service))]
        if actor:
            args.extend(["-H", "Authorization: Bearer " + self.tokens[actor]])
        url = "http://127.0.0.1:5088" + route + "/service-class"
        return int(command(self.host, *args, url).stdout)

    def observe(self, label, revision, dates, reason=None, *, notes=NOTES, other=False):
        """Check the full explanation and the ordinary endpoint, including the override identity."""
        route = self.other if other else self.order
        response = classified(revision, self.instant, dates, notes, reason)
        require(label, self.read(route), (200, response))
        status, terms, identity = release.oracle.delivery(self.host, self.operator, route)
        owner = dates[0]["actor"] if dates else None
        expected = dict(requestedShipDate=dates[0]["value"] if dates else "",
                        deliveryNote=notes[0]["value"] if notes else "", protectedBy=owner or "")
        require(label + "/live", (status, terms, bool(identity)), (200, expected, bool(owner)))
        return identity

    def enroll(self):
        """Prove authorization, original history and the unknown age of an inherited proposal."""
        for actor, status in ((None, 401), ("planner", 403), ("partner_a", 403), ("ACTIVITY_Bot", 403)):
            require("service/" + str(actor), self.classify("ordinary", actor=actor), status)
        require("service/invalid", self.classify("legacy"), 400)
        require("service/missing", self.classify("ordinary", missing=True), 404)
        require("prior/latest", self.read(self.order), (200, old.LEDGER[9]))
        require("service/b", self.classify("expedited"), 204)
        self.observe("unknown", 10, [old.P11], "unknown-time", notes=old.EQUAL)
        require("service/a", self.classify("ordinary", other=True), 204)
        require("other/plan", self.plan(4, other=True, requestedShipDate="2027-02-21", issuedAt=START), 204)
        self.observe("ordinary", 3, [], "ordinary", notes=[], other=True)

    def propose(self):
        """The source time is fixed even when the proposal arrives again the following day."""
        proposal = dict(requestedShipDate=PROPOSAL["value"], issuedAt=START)
        require("bad-time", self.plan(905, **(proposal | {"issuedAt": 0})), 400)
        require("submit", self.plan(905, **proposal), 204)
        self.observe("issued", 11, [PROPOSAL, old.P11], notes=old.EQUAL)
        require("switch", self.classify("ordinary"), 204)
        self.observe("downgrade", 12, [old.P11], "ordinary", notes=old.EQUAL)
        require("restore", self.classify("expedited"), 204)
        self.clock(END - 1)
        require("same", self.plan(905, **proposal), 204)
        require("same/time", self.plan(905, **(proposal | {"issuedAt": END - 1})), 409)
        self.observe("retry", 13, [PROPOSAL, old.P11], notes=old.EQUAL)
        require("note-only", self.plan(906, deliveryNote="North"), 204)
        self.observe("before", 14, [PROPOSAL, old.P11])
        self.observe("ordinary/before", 3, [], "ordinary", notes=[], other=True)

    def expire(self):
        """No writes during expiry. Only the frozen service clock and process lifetime change."""
        self.observe("boundary", 14, [old.P11], "expired")
        self.observe("ordinary/at", 3, [], "ordinary", notes=[], other=True)
        self.clock(END + 1)
        self.observe("after", 14, [old.P11], "expired")
        self.observe("ordinary/after", 3, [], "ordinary", notes=[], other=True)
        require("other/upgrade", self.classify("expedited", other=True), 204)
        self.observe("empty", 4, [], "expired", notes=[], other=True)
        require("late", self.plan(907, requestedShipDate="2027-02-17", issuedAt=START - 100), 204)
        self.observe("late/ignored", 15, [old.P11], "expired")

    def protect(self):
        """Retain the promise while both underlying proposals change. Release to the newest eligible date."""
        require("promise", i7.oracle.reschedule(self.host, self.operator, self.order, MANUAL["value"]), 204)
        identity = self.observe("protected", 16, [MANUAL, old.P11], "expired")
        require("replacement", self.plan(908, requestedShipDate=FRESH["value"], issuedAt=END + 1), 204)
        self.observe("fresh", 17, [MANUAL, FRESH, old.P11])
        self.page(0)
        self.observe("hidden", 18, [MANUAL, FRESH, TWELVE])
        require("release", release.oracle.delivery(self.host, self.operator, self.order, post=True,
                                                   identity=identity), release.oracle.OK)
        self.observe("replacement/wins", 19, [FRESH, TWELVE])
        self.clock(END + 86401)
        require("duplicate-after-expiry", self.plan(908, requestedShipDate=FRESH["value"], issuedAt=END + 1), 204)
        self.observe("latest-partner", 19, [TWELVE], "expired")
        self.origin(12)

    def protected_expiry(self):
        """Cross both ends of a second source's window under a manual promise without a partner fallback."""
        future = self.instant + 60
        require("future", self.plan(5, other=True, requestedShipDate="2027-02-24", issuedAt=future), 204)
        self.observe("not-yet", 5, [], "not-yet-effective", notes=[], other=True)
        require("lock", i7.oracle.reschedule(self.host, self.operator, self.other, MANUAL["value"]), 204)
        self.clock(future)
        plan = old.candidate("planning", "2027-02-24", 5)
        identity = self.observe("start/locked", 6, [MANUAL, plan], notes=[], other=True)
        self.clock(future + 86400)
        same = self.observe("end/locked", 6, [MANUAL], "expired", notes=[], other=True)
        require("same-promise", same, identity)

    def history(self):
        """Replay two times at one revision and every pre-upgrade answer after a second restart."""
        path = self.order + old.ROUTE + "?at=14"
        require("pair", request(self.host, self.operator, path)[0], 400)
        for instant, dates, reason in ((END - 1, [PROPOSAL, old.P11], None), (END, [old.P11], "expired")):
            result = request(self.host, self.operator, path + "&asOf=" + str(instant))
            require("as-of/" + str(instant), result, (200, classified(14, instant, dates, NOTES, reason)))
        for index, answer in enumerate(old.LEDGER):
            require("legacy/" + str(index), self.read(self.order, index), (200, answer))
        require("inventory", intake.counts(self.db, self.layout), self.counts)
        self.observe("restored", 19, [TWELVE], "expired")

    def exercise(self):
        """Run one deterministic scenario on a restored database with isolated writer and reader processes."""
        self.clock(START)
        with serve(self.host):
            i7.checks.await_idle(self.host, self.source, "handoff", 0)
            self.enroll()
            self.propose()
        self.clock(END)
        with serve(self.host):
            self.expire()
            self.protect()
            self.protected_expiry()
        with serve(self.host):
            self.history()
        return dict(kind="passed", restarts=2, legacy=10, boundary=[END - 1, END, END + 1],
                    latestPartner=12, serviceClasses=2)
