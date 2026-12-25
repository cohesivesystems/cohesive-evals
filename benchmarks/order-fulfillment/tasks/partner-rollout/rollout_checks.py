"""Evaluate the six orders from private source facts at a fixed instant across interrupted rollout."""

from concurrent.futures import ThreadPoolExecutor

from prepare_rollout import EXTRA, NOW, i7, intake, prior, serve
from prepare_history import release
from grade_release import command
from intake_checks import request, require

ROUTE = "/warehouses/north/delivery-policy"
facts = prior.oracle
candidate = facts.old.candidate


def expected(name, switched=False, amended=False):
    """Rank the fixture facts independently, retaining ties and manual and expired alternatives."""
    reason = None
    if name == "manual":
        revision = 6
        dates = [facts.MANUAL]
        notes = []
        reason = "expired"
    else:
        if name == "live":
            revision = 21 if amended else 20
            origin = candidate("partner", "2027-02-13", 13) if amended else facts.TWELVE
            plan = candidate("planning", "2027-02-27", 909)
            notes = facts.NOTES
        else:
            revision = 2
            _, _, date, planned, issued = EXTRA[name]
            origin = candidate("partner", date, 1)
            plan = candidate("planning", planned, 1)
            notes = [candidate("partner", name, 1)]
            if NOW >= issued + 86400:
                reason = "expired"
        dates = [origin, plan] if switched else [plan, origin]
        if reason:
            dates = [origin]
    result = facts.classified(revision + int(switched), NOW, dates, notes, reason)
    if switched:
        result["date"].update(rule="date/v3", priority=["operator", "partner", "planning"])
    return result


def interrupted_post(host, token):
    """Accept a disconnected rollout only when curl indicates a dropped reply without a status."""
    reply = command(host, "curl", "-qsS", "--max-time", "25", "-o", "/dev/null", "-w", "%{http_code}",
                    "-X", "POST", "-H", "Authorization: Bearer " + token, "http://127.0.0.1:5088" + ROUTE,
                    check=False)
    if reply.returncode in (52, 56) and reply.stdout == "000":
        return None
    reply.check_returncode()
    return int(reply.stdout)


class Rollout(facts.Freshness):
    """Require public reads, source progress and physical writes to agree on each restore."""

    def check_order(self, name, label, *, switched=False, amended=False):
        """Compare both public views to the approved roster and independently ranked contributions."""
        route = i7.oracle.path(self.ids[name])
        answer = expected(name, switched, amended)
        require(label, self.read(route), (200, answer))
        winner = answer["date"]["winner"]
        note = answer["note"]["winner"]
        value = dict(requestedShipDate=winner["value"], protectedBy=winner["actor"] or "",
                     deliveryNote=note["value"] if note else "")
        status, terms, identity = release.oracle.delivery(self.host, self.operator, route)
        require(label + "/delivery", (status, terms, bool(identity)), (200, value, name == "manual"))
        if name == "manual":
            if self.promise is None:
                self.promise = identity
            require(label + "/promise", identity, self.promise)

    def retained_history(self):
        """Check every pre-switch head, the intervening amendment and the exact next-revision boundary."""
        for name in ("first", "live", "manual", "equal", "expired", "other"):
            route = i7.oracle.path(self.ids[name]) + facts.old.ROUTE
            old = expected(name)
            current = expected(name, name != "other", name == "live")
            history = [old]
            if name == "live":
                history.append(expected(name, amended=True))
            if name != "other":
                history.append(current)
            for answer in history:
                at = answer["revision"]
                path = f"{route}?at={at}&asOf={NOW}"
                require(f"history/{name}/{at}", request(self.host, self.operator, path), (200, answer))
            missing = current["revision"] + 1
            require("no-extra/" + name, request(self.host, self.operator, f"{route}?at={missing}&asOf={NOW}"),
                    (404, None))
        for index, answer in enumerate(facts.old.LEDGER):
            require("legacy/" + str(index), self.read(self.order, index), (200, answer))

    def interrupt_rollout(self):
        """Observe one committed order, block the second commit, amend the third and kill the process."""
        recovery = i7.checks.recovery
        match = "NEW.external_id = 'ext-17' AND NEW.partner = 'partner-a'"
        with ThreadPoolExecutor(1) as pool, recovery.interrupt(self.db, self.table, match):
            pending = pool.submit(interrupted_post, self.host, self.operator)
            recovery.wait_for_commit(self.db)
            self.check_order("first", "partial/first", switched=True)
            self.page(0)
            self.check_order("live", "partial/amendment", amended=True)
            recovery.stop(self.host)
            require("partial/no-reply", pending.result(), None)

    def finish(self):
        """Reissue the command and verify every order, including the untouched warehouse."""
        require("apply", request(self.host, self.operator, ROUTE, post=True), (204, None))
        for name in ("first", "manual", "live", "expired", "equal", "other"):
            self.check_order(name, "final/" + name, switched=name != "other", amended=name == "live")

    def exercise(self, ids):
        """Run the real recovery path and require identical versions through two completed retries."""
        self.ids = ids
        self.clock(NOW)
        with serve(self.host):
            i7.checks.await_idle(self.host, self.source, "ready", 0)
            original = self.versions()
            for actor, code in ((None, 401), ("partner_b", 403), ("planner", 403), ("ACTIVITY_Bot", 403)):
                require("access/" + str(actor), request(self.host, self.tokens.get(actor), ROUTE, post=True)[0], code)
            south = ROUTE.replace("north", "south")
            require("unapproved", request(self.host, self.operator, south, post=True)[0], 404)
            require("access/no-write", self.versions(), original)
            for name in ids:
                self.check_order(name, "initial/" + name)
            self.interrupt_rollout()
        with serve(self.host):
            self.check_order("first", "restart/first", switched=True)
            self.check_order("manual", "restart/rollback")
            self.check_order("live", "restart/live", amended=True)
            before = self.versions(include_order=False)
            self.finish()
            require("apply/no-replay", self.versions(include_order=False), before)
            after = self.versions()
            self.finish()
            require("repeat/no-writes", self.versions(), after)
        start = len(i7.checks.trace(self.source))
        with serve(self.host):
            i7.checks.await_idle(self.host, self.source, "restart", 1, start=start)
            self.finish()
            require("restored/no-writes", self.versions(), after)
            self.retained_history()
            require("business/unchanged", after[0], original[0])
        trace = [tuple(row) for row in i7.checks.trace(self.source)]
        page = ("cartons", 0, "page")
        require("provider/page", trace.count(page), 1)
        split = trace.index(page)
        require("provider/open", sorted(set(trace[:split])), [("cartons", 0, "idle")])
        require("provider/retained", sorted(set(trace[split + 1:])), [("cartons", 1, "idle")])
        return dict(kind="passed", approved=5, other=1, changedDates=2, amendment=13,
                    interruptedAt=2, retriesAfterSuccess=2, restarts=2, legacy=10, providerPages=1)
