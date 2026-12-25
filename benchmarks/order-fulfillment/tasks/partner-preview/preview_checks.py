"""Independently recompute both decisions and compare them with real commits on isolated restores."""

from datetime import datetime, timezone

from prepare_preview import NOW, EXTRA, i7, intake, prior, serve
from intake_checks import request, require
from prepare_history import release

rollout = prior.oracle
NORTH = ("first", "manual", "live", "expired", "equal")
LATER = NOW + 120
PREVIEW = rollout.ROUTE + "/preview"
APPLY = rollout.ROUTE + "/v4"


def decisions(name, amended=False, instant=NOW):
    """Rank private facts at the cutoff. A new planning amendment changes only the live order."""
    revision = {"manual": 7, "live": 22}.get(name, 3)
    if name == "manual":
        promise = rollout.facts.classified(revision, instant, [rollout.facts.MANUAL], [], "expired")["date"]
        return (revision, promise | {"rule": "date/v3", "priority": ["operator", "partner", "planning"]},
                promise | {"rule": "date/v4"})
    if name == "live":
        origin = rollout.candidate("partner", "2027-02-13", 13)
        plan = rollout.candidate("planning", "2027-02-28", 910) if amended else rollout.candidate(
            "planning", "2027-02-27", 909)
        issued = LATER if amended else NOW - 3600
        revision += int(amended)
    else:
        _, _, date, planned, issued = EXTRA[name]
        origin = rollout.candidate("partner", date, 1)
        plan = rollout.candidate("planning", planned, 1)

    def rank(rule, window, priority):
        """Include the precise exclusion on a proposal outside the policy's half-open time range."""
        reason = "not-yet-effective" if instant < issued else "expired" if instant >= issued + window else None
        candidates = [origin] if reason else priority
        result = rollout.facts.classified(revision, instant, candidates, [], reason)["date"]
        result["rule"] = rule
        if rule == "date/v3":
            result["priority"] = ["operator", "partner", "planning"]
        return result

    return revision, rank("date/v3", 86400, [origin, plan]), rank("date/v4", 1800, [plan, origin])


def expected(ids, amended=False, instant=NOW):
    """Keep the affected sets independent of the report and the condition's counting code."""
    # This finite schedule intentionally pins the population separately from the ranking helper.
    values, sources = {
        (False, NOW): ({"first"}, {"first", "equal"}),
        (False, NOW + 1200): (set(), set()),
        (True, LATER): ({"first", "live"}, {"first", "live", "equal"}),
    }[amended, instant]
    rows = []
    for name in NORTH:
        revision, before, after = decisions(name, amended, instant)
        rows.append(dict(id=ids[name], revision=revision, before=before, after=after,
                         valueChanged=name in values, sourceChanged=name in sources))
    impact = dict(proposedRule="date/v4", asOf=datetime.fromtimestamp(instant, timezone.utc).isoformat(),
                  rows=rows, affected=len(values | sources), valueChanges=len(values), sourceChanges=len(sources))
    return dict(warehouse="north", impact=impact)


def query(instant, pins=None):
    """Construct an authorized preview path without deriving any expected values from the candidate."""
    return f"{PREVIEW}?asOf={instant}" + ("" if pins is None else "&at=" + pins)


class Preview(rollout.Rollout):
    """Check read-only behavior on one database and approval independently on two disposable copies."""

    def ready(self, start):
        """Observe the one scheduled startup poll before measuring preview traffic."""
        event = ["cartons", 0, "idle"]
        rows = i7.formats.backfill.checks.await_event(self.host, self.source, "start", event, start + 1)
        require("provider/start", rows, [event] * (start + 1))

    def unchanged(self, label, before):
        """Include audits, receipts, ingestion cursors and even no-op writes via PostgreSQL xmin."""
        versions, traffic = before
        require(label + "/no-write", intake.postgres_versions(self.db), versions)
        require(label + "/no-calls", i7.checks.trace(self.source), traffic)

    def access(self):
        """Reject unauthorized calls on both routes and enforce the approved warehouse."""
        for route in (query(NOW), APPLY):
            for actor, status in ((None, 401), ("partner_a", 403), ("planner", 403), ("ACTIVITY_Bot", 403)):
                reply = request(self.host, self.tokens.get(actor), route, post=route == APPLY)
                require("access/" + str(actor), reply, (status, None))
            other = request(self.host, self.operator, route.replace("/north/", "/south/"), post=route == APPLY)
            require("outside", other, (404, None))

    def invalid_pins(self):
        """A missing or stale historical cut cannot silently fall back to a later revision."""
        for path, code in ((query(-1), 400), (query(NOW, "3,7"), 400), (query(NOW, "3,7,x,3,3"), 400),
                           (query(NOW, "3,7,99,3,3"), 404), (query(NOW, "2,7,22,3,3"), 409)):
            require("pins/" + path, request(self.host, self.operator, path), (code, None))

    def amend(self):
        """Replace planning revision 909 after the first preview, leaving the partner as v3 winner."""
        self.clock(LATER)
        require("planning/910", self.plan(910, requestedShipDate="2027-02-28", issuedAt=LATER), 204)

    def preview(self, label, instant, *, amended=False, pins=None):
        """Check full decisions, not just row counts. Return the actual prediction for later comparison."""
        actual = request(self.host, self.operator, query(instant, pins))
        require(label + "/status", actual[0], 200)
        answer = expected(self.ids, amended, instant)
        rows = actual[1].get("impact", {}).get("rows", [])
        require(label + "/population", len(rows), len(NORTH))
        for name, observed, wanted in zip(NORTH, rows, answer["impact"]["rows"]):
            require(label + "/" + name, observed, wanted)
        require(label + "/totals", actual[1], answer)
        return actual[1]["impact"]["rows"]

    def live(self, ids):
        """Preview twice, amend, replay the recorded revisions and test the exact expiry boundary."""
        self.ids = ids
        self.clock(NOW)
        with serve(self.host):
            self.ready(0)
            before = intake.postgres_versions(self.db), i7.checks.trace(self.source)
            self.access()
            original = self.preview("initial", NOW)
            require("repeat", self.preview("repeat", NOW), original)
            self.preview("boundary", NOW + 1200)
            self.unchanged("initial", before)
            self.amend()
            before = intake.postgres_versions(self.db), i7.checks.trace(self.source)
            current = self.preview("latest", LATER, amended=True)
            pins = ",".join(str(row["revision"]) for row in original)
            require("replay", self.preview("pinned", NOW, pins=pins), original)
            self.invalid_pins()
            self.unchanged("amended", before)
        return original, current

    def approve(self, ids, prediction, amended, start):
        """Execute on a separate restore, then compare the committed and historical public decisions."""
        self.ids = ids
        self.clock(NOW)
        with serve(self.host):
            self.ready(start)
            if amended:
                self.amend()
            versions = self.versions(include_order=False)
            require("approve", request(self.host, self.operator, APPLY, post=True), (204, None))
            for name, row in zip(NORTH, prediction, strict=True):
                route = i7.oracle.path(ids[name])
                old = f'{route}{rollout.facts.old.ROUTE}?at={row["revision"]}&asOf={self.instant}'
                code, prior_date = request(self.host, self.operator, old)
                require("before/status/" + name, code, 200)
                require("before/" + name, prior_date["date"], row["before"])
                result = self.read(route)[1]
                require("commit/" + name, result["date"], row["after"])
                require("revision/" + name, result["revision"], row["revision"] + 1)
                require("note/" + name, result["note"], rollout.expected(name)["note"])
                status, terms, _ = release.oracle.delivery(self.host, self.operator, route)
                require("delivery/" + name, (status, terms["requestedShipDate"]), (200, row["after"]["winner"]["value"]))
            south = rollout.expected("other") | {"evaluatedAt": self.instant}
            require("south", self.read(i7.oracle.path(ids["other"])), (200, south))
            require("business", self.versions(include_order=False), versions)
            before = intake.postgres_versions(self.db), i7.checks.trace(self.source)
            require("no-longer-v3", request(self.host, self.operator, query(self.instant)), (409, None))
            pins = ",".join(str(row["revision"]) for row in prediction)
            historical = self.preview("approved", self.instant, amended=amended, pins=pins)
            require("approved/pinned", historical, prediction)
            require("retry", request(self.host, self.operator, APPLY, post=True), (204, None))
            self.unchanged("retry", before)
