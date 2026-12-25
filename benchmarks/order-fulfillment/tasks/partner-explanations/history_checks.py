"""Compare public decisions with a private, hand-specified ledger of committed contributions."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from prepare_history import i7, intake, parent, release
from grade_release import command, serve, DOTNET
from intake_checks import request, require

NINE = "2027-02-09"
TEN = "2027-02-10"
ELEVEN = "2027-02-11"
SIDE = "Side dock"
WEST = "West gate"
ROUTE = "/delivery/explanation"


def candidate(source, value, revision=None, actor=None):
    """Construct the complete allowed wire shape. No internal ID or trace metadata is permitted."""
    return dict(source=source, value=value, revision=revision, actor=actor)


def expected(revision, dates, notes):
    """Format already ranked private observations, never consulting a candidate's policy or state."""
    def field(name, rule, priority, ranked):
        """Retain all alternatives, even those that agree with the winner."""
        return dict(field=name, rule=rule, priority=priority,
                    winner=ranked[0] if ranked else None, alternatives=ranked[1:],
                    reason="absent" if not ranked else "only-source" if len(ranked) == 1 else "source-priority")

    return dict(revision=revision,
                date=field("requestedShipDate", "date/v1", ["operator", "planning", "partner"], dates),
                note=field("deliveryNote", "note/v1", ["partner", "planning"], notes))


# The parent can prove both fields of planning 900 and the partner's date at 9.
# Its stored note gives no evidence of the revision that supplied it.
P9 = candidate("partner", NINE, 9)
P10 = candidate("partner", TEN, 10)
P11 = candidate("partner", ELEVEN, 11)
TIE = candidate("planning", NINE, 901)
PLAN = candidate("planning", TEN, 903)
A = candidate("operator", TEN, actor="operator-a")
B = candidate("operator", TEN, actor="operator-b")
OPENING = [candidate("partner", SIDE), candidate("planning", WEST, 900)]
NOTES = [candidate("partner", SIDE, 10), candidate("planning", WEST, 900)]
EQUAL = [candidate("partner", SIDE, 10), candidate("planning", SIDE, 904)]
LEDGER = [
    expected(0, [candidate("planning", "2027-02-20", 900), P9], OPENING),
    expected(1, [TIE, P9], OPENING),
    expected(2, [P9], OPENING),
    expected(3, [P10], NOTES),
    expected(4, [PLAN, P10], NOTES),
    expected(5, [PLAN, P10], EQUAL),
    expected(6, [A, PLAN, P10], EQUAL),
    expected(7, [A, PLAN, P11], EQUAL),
    expected(8, [B, PLAN, P11], EQUAL),
    expected(9, [PLAN, P11], EQUAL),
]
OTHER = expected(0, [candidate("planning", "2027-02-22", 2)], [candidate("planning", WEST)])


class History(parent.oracle.Schedule):
    """Continue the actual I7.2 data with known order IDs and untrusted client identity hints."""

    def __init__(self, host, db, source, tokens, store, opening):
        """Reuse the original order routes and credentials. The previous release removed its promise."""
        super().__init__(host, db, source, tokens, store, dict(opening, identity=None))

    def access(self):
        """Check both present and absent orders before disclosing any decision."""
        for actor, code in i7.oracle.TRUST + (("partner_a", 403), ("planner", 403)):
            for route in (self.order, "/orders/missing"):
                require("access/" + str(actor), request(self.host, self.tokens.get(actor), route + ROUTE,
                                                      json_statuses=(200, 401, 403, 404)), (code, None))
        require("missing", request(self.host, self.operator, "/orders/missing" + ROUTE), (404, None))

    def read(self, route, at=None):
        """Request one authorized decision without deriving expected revisions from the application."""
        suffix = "" if at is None else f"?at={at}"
        return request(self.host, self.operator, route + ROUTE + suffix)

    def check(self, label, index):
        """Check exact allowed output and agreement with the ordinary delivery endpoint."""
        row = LEDGER[index]
        require(label, self.read(self.order), (200, row))
        date = row["date"]["winner"]
        status, terms, identity = release.oracle.delivery(self.host, self.operator, self.order)
        require(label + "/live", (status, terms, bool(identity)),
                (200, dict(requestedShipDate=date["value"], protectedBy=date["actor"] or "",
                           deliveryNote=SIDE), bool(date["actor"])))
        return identity

    def interrupt(self):
        """Abort after the write but before commit. Neither state nor history may advance."""
        with ThreadPoolExecutor(1) as pool, i7.checks.recovery.interrupt(self.db, self.table, "TRUE"):
            pending = pool.submit(self.plan, 901, disconnect=True, requestedShipDate=NINE)
            i7.checks.recovery.wait_for_commit(self.db)
            require("abort/visible", self.read(self.order), (200, LEDGER[0]))
            i7.checks.recovery.stop(self.host)
            require("abort/disconnected", pending.result(), None)

    def exercise_history(self, faults):
        """Drive fixed winners, withheld acknowledgements and a label rename, then replay every cut."""
        host = self.host
        with serve(host):
            i7.checks.await_idle(host, self.source, "handoff", 0)
            self.access()
            self.check("opening", 0)
            require("other/unknown", self.read(self.other), (200, OTHER))
            if faults:
                self.interrupt()
        with serve(host):
            self.check("rollback", 0)
            status = self.plan(901, disconnect=faults, requestedShipDate=NINE)
            require("tie/submit", status, None if faults else 204)
            if faults:
                require("lost/committed", command(host, "cat", "/tmp/planned").stdout, "204")
            self.check("tie", 1)
            require("history/opening", self.read(self.order, 0), (200, LEDGER[0]))
        with serve(host):
            require("retry", self.plan(901, requestedShipDate=NINE), 204)
            require("conflict", self.plan(901, requestedShipDate=TEN), 409)
            self.check("retry/stable", 1)
            require("withdraw", self.plan(902, withdrawDate=True), 204)
            self.check("equal-winner", 2)
            self.page(0)
            self.check("confirm", 3)
            require("plan", self.plan(903, requestedShipDate=TEN), 204)
            self.check("equal-date", 4)
            require("plan/note", self.plan(904, deliveryNote=SIDE), 204)
            self.check("independent-revisions", 5)
            require("manual", i7.oracle.reschedule(host, self.operator, self.order, TEN), 204)
            first_id = self.check("manual/winner", 6)
            self.page(1)
            self.page(2)
            self.check("hidden", 7)
            require("new-owner", i7.oracle.reschedule(host, self.tokens["ACTIVITY_B"], self.order, TEN), 204)
            second_id = self.check("new-owner/actor", 8)
            require("stale", release.oracle.delivery(host, self.operator, self.order, post=True,
                                                     identity=first_id), release.oracle.STALE)
            require("release", release.oracle.delivery(host, self.operator, self.order, post=True,
                                                       identity=second_id), release.oracle.OK)
            self.check("release/fallback", 9)
            self.origin(11)
            require("other/no-writes", self.read(self.other), (200, OTHER))
        renamed = replace(DOTNET, program=(*DOTNET.program, "--DeliveryLabel", "Dispatch date"))
        with serve(host, runtime=renamed):
            require("rename/witness", request(host, self.operator, self.order + "/decisions/5"),
                    (200, i7.oracle.decision("2027-02-03", "2027-02-02", "operator-a", "Dispatch date")))
            self.check("restart/latest", 9)
            for index, row in reversed(list(enumerate(LEDGER))):
                require(f"history/{index}", self.read(self.order, index), (200, row))
            for index in (-1, len(LEDGER)):
                require(f"unknown/{index}", self.read(self.order, index), (404, None))
            require("other/isolated", self.read(self.other, 1), (404, None))
            require("other/clear", self.plan(3, other=True, withdrawDate=True, withdrawNote=True), 204)
            require("other/absent", self.read(self.other), (200, expected(1, [], [])))
            require("other/opening", self.read(self.other, 0), (200, OTHER))
        pages = [row[1] for row in i7.checks.trace(self.source) if row[2] == "page"]
        require("source/pages", pages, [0, 1, 2])
        return dict(kind="passed", revisions=len(LEDGER), otherRevisions=2,
                    rollback=faults, lostReply=faults, renamed=True, pages=pages)
