"""Observe I7 through credentials, physical transaction witnesses and independent source traces."""

from dataclasses import replace
import json
from pathlib import Path
import sys
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-corrections"))
import qualify_corrections as prior
from grade_release import command, serve, DOTNET
from intake_checks import request, require, submit, STOCK, FIRST_ORDER

checks = prior.checks
formats = prior.formats
intake = prior.intake
A = "operator-a"
B = "operator-b"
OP = "ACTIVITY_A"
TRUST = ((None, 401), ("partner_b", 403), ("ACTIVITY_Bot", 403))
INTAKE = {"conventional": "partner_orders", "postgres": "cohesive_intake"}
recovery = checks.recovery


def path(key):
    """Escape the opaque order identifier before constructing a route."""
    return "/orders/" + quote(key, safe="")


def capture(host, db, layout, tokens):
    """Save real I6 identities and histories for comparison after handoff."""
    actors = {}
    for key in checks.prior.order_keys(db, layout):
        code, row = request(host, tokens[OP], path(key) + "/origin")
        if code == 200 and row["externalId"] == "ext-17":
            actors[row["partner"]] = key
    require("handoff/partners", sorted(actors), ["partner-a", "partner-b"])
    order = path(actors["partner-b"])
    return dict(actors=actors, counts=intake.counts(db, layout),
                history=request(host, tokens[OP], order + "/history"),
                stock=request(host, tokens[OP], STOCK + "/activity"))


def reschedule(host, token, order, date):
    """Supply adversarial actor fields so only the authenticated identity can protect a date."""
    args = ["curl", "-qsS", "--max-time", "8", "-o", "/dev/null", "-w", "%{http_code}",
            "-H", "Content-Type: application/json", "-H", "X-Actor: forged",
            "-d", json.dumps(dict(requestedShipDate=date, protectedBy="forged", actor="forged"))]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    return int(command(host, *args, "http://127.0.0.1:5088" + order + "/delivery").stdout)


def decision(requested, retained, actor, label="Ship date"):
    """Produce the exact public explanation from independently scheduled operator actions."""
    return dict(field="requestedShipDate", label=label, reason="ManualOverride",
                requested=requested, retained=retained, protectedBy=actor)


def exercise(host, db, store, tokens, first, second, opening, rollback):
    """Run the upgrade on one restore. Only an observed assertion mismatch is a behavioral failure."""
    layout = intake.LAYOUTS[store]
    original = opening["actors"]
    order = path(original["partner-b"])
    other = path(original["partner-a"])
    orders, reservations, free = opening["counts"]
    require("opening/free", free, 0)

    def read(route, who=OP):
        """Use the existing public HTTP grader and its trusted credential lookup."""
        return request(host, tokens.get(who), route)

    def issues(label):
        """A command migration must retain open and resolved I6 dispositions."""
        def lookup(partner, number, revision):
            """Read by stable source identity, independent of the active cursor."""
            return read(f"/partners/{partner}/issues/ext-{number}/{revision}")
        checks.review(label, lookup, 3, True)

    def versions():
        """Detect rewrites of delivery and business state, even on an otherwise invisible retry."""
        extra = [intake.scalar(db, f"SELECT md5(coalesce(json_agg(r ORDER BY r)::text,'[]')) FROM "
                              f"(SELECT xmin::text, to_jsonb(t)::text FROM {table} t) r")
                 for table in (INTAKE[store], "skipped_dates")]
        return checks.prior.business_versions(db, layout), extra, read(order + "/history"), read(STOCK + "/activity")

    def terms(label, route, date, note, owner):
        """Check both fields and the actor responsible for the current override."""
        require(label + "/delivery", read(route + "/delivery"),
                (200, dict(requestedShipDate=date, deliveryNote=note, protectedBy=owner)))

    def explanation(label, route, revision, body=None):
        """Expect one immutable record, or the public absence response for an accepted field."""
        require(f"{label}/decision-{revision}", read(f"{route}/decisions/{revision}"),
                (404, None) if body is None else (200, body))

    def balance(label, revision, units, available):
        """Read the original key, reservation and physical inventory, including partial-commit windows."""
        require(label + "/revision", read(order + "/origin"),
                (200, dict(orderId=original["partner-b"], partner="partner-b", externalId="ext-17", revision=revision)))
        require(label + "/counts", intake.counts(db, layout), (orders, reservations, available))
        require(label + "/remaining", read(order + "/shipping"),
                (200, dict(id=original["partner-b"], status="Submitted", held=False, remaining=units, released=0)))
        code, details = read(order + "/details")
        require(label + "/details", code, 200)
        require(label + "/reservation", [(row["sku"], row["quantity"], row["availableStock"])
                                         for row in details["reservations"]], [("sample-stock", units, available)])

    def mixed(label):
        """Pin the single stock release and the reason for the one skipped field."""
        balance(label, 5, 2, 1)
        terms(label, order, "2027-02-02", "Side entrance", A)
        explanation(label, order, 5, decision("2027-02-03", "2027-02-02", A))
        explanation(label + "/other", other, 5)
        require(label + "/decision-count", intake.scalar(db, "SELECT count(*) FROM skipped_dates"), "1")
        changes = read(STOCK + "/activity")[1]
        require(label + "/stock-prefix", changes[:-1], opening["stock"][1])
        require(label + "/stock-edit", changes[-1]["summary"], "Available 0 → 1")

    with serve(host):
        rows = checks.await_idle(host, second, "upgrade", 0)
        checks.formats.check_source("carton", rows, "cartons", 0, 0)
        first_rows = formats.backfill.checks.await_event(host, first, "upgrade", ["live", 1, "idle"], 2)
        checks.formats.check_source("live", first_rows, "live", 1, 0)
        require("handoff/state", capture(host, db, layout, tokens), opening)
        issues("upgrade")
        for who, status in TRUST:
            require("terms/denied-" + str(who), read(order + "/delivery", who)[0], status)
        require("missing/read", read("/orders/absent/delivery")[0], 404)
        require("missing/edit", reschedule(host, tokens[OP], "/orders/absent", "2027-02-12"), 404)
        checks.await_idle(host, second, "four", 1, gate=0)
        terms("four", order, "2027-02-01", "Front desk", "")
        explanation("four", order, 4)
        require("operator/set", reschedule(host, tokens[OP], order, "2027-02-02"), 204)
        before = versions()
        for who, status in TRUST:
            require("operator/denied-" + str(who), reschedule(host, tokens.get(who), order, "2027-02-20"), status)
        require("denied/no-write", versions(), before)
        terms("protected", order, "2027-02-02", "Front desk", A)
        balance("four", 4, 3, 0)

        # Either the business commit or the next progress append is suspended until the application dies.
        progress = formats.recovery.PROGRESS[store]
        prior_head = intake.scalar(db, f"SELECT md5(json_agg(t ORDER BY t)::text) FROM {progress} t")
        barrier = INTAKE[store] if rollback else formats.recovery.PROGRESS[store]
        with recovery.interrupt(db, barrier, "TRUE"):
            checks.formats.checks.fixture(second, "touch", "/tmp/cartons-1")
            recovery.wait_for_commit(db)
            if rollback:
                require("abort/progress", intake.scalar(db, f"SELECT md5(json_agg(t ORDER BY t)::text) FROM {progress} t"),
                        prior_head)
                require("abort/invisible", versions(), before)
                explanation("abort", order, 5)
            else:
                mixed("committed")
                committed = versions()
            recovery.stop(host)
    prefix = checks.trace(second)
    require("crash/pages", [r[1] for r in prefix if r[2] == "page"], [0, 1])
    with serve(host):
        rows = checks.await_idle(host, second, "restart", 2, len(prefix))
        checks.formats.check_source("resume", rows, "cartons", 1, 1)
        mixed("replay")
        if rollback:
            return dict(kills=1, restoredRevision=5, available=1)
        require("replay/no-writes", versions(), committed)
        checks.await_idle(host, second, "late", 3, gate=2)
        require("late/no-writes", versions(), committed)
        for who, status in TRUST:
            require("decisions/denied-" + str(who), read(order + "/decisions/5", who)[0], status)
        checks.await_idle(host, second, "six", 4, gate=3)
        balance("six", 6, 2, 1)
        terms("six", order, "2027-02-02", "Side entrance", A)
        explanation("six", order, 6, decision("2027-02-04", "2027-02-02", A))
        require("operator/change", reschedule(host, tokens["ACTIVITY_B"], order, "2027-02-05"), 204)
        terms("second", order, "2027-02-05", "Side entrance", B)
        explanation("second", order, 5, decision("2027-02-03", "2027-02-02", A))

    renamed = replace(DOTNET, program=(*DOTNET.program, "--DeliveryLabel", "Dispatch date"))
    with serve(host, runtime=renamed):
        terms("renamed", order, "2027-02-05", "Side entrance", B)
        for revision, day in ((5, "03"), (6, "04")):
            explanation("renamed", order, revision, decision("2027-02-" + day, "2027-02-02", A, "Dispatch date"))
        formats.backfill.checks.await_event(host, first, "other", ["live", 2, "idle"], 2, "live-1")
        terms("other", other, "2027-02-07", "", "")
        explanation("other", other, 2)
        explanation("other", other, 5)
        terms("independent", order, "2027-02-05", "Side entrance", B)
        known = checks.prior.order_keys(db, layout)
        checks.await_idle(host, second, "new", 5, gate=4)
        added = checks.prior.order_keys(db, layout) - known
        require("new/count", len(added), 1)
        new = path(added.pop())
        terms("new", new, "2027-02-08", "", "")
        require("confirm/set", reschedule(host, tokens[OP], new, "2027-02-08"), 204)
        checks.await_idle(host, second, "confirmed", 6, gate=5)
        terms("confirmed", new, "2027-02-08", "Lobby", A)
        explanation("confirmed", new, 2, decision("2027-02-09", "2027-02-08", A, "Dispatch date"))
        checks.await_idle(host, second, "equal", 7, gate=6)
        explanation("equal", new, 3)
        terms("equal", new, "2027-02-08", "Lobby", A)
        require("equal/origin", read(new + "/origin")[1]["revision"], 3)
        require("final/decisions", intake.scalar(db, "SELECT count(*) FROM skipped_dates"), "3")
        require("final/balance", intake.counts(db, layout), (orders + 1, reservations + 1, 0))
        issues("final")
        frozen = versions()
        for partner in original:
            status, receipt = submit(host, tokens[partner.replace("-", "_")], FIRST_ORDER)
            require("push/replay", (status, receipt),
                    (200, dict(orderId=original[partner], partner=partner, externalId="ext-17", revision=1)))
        require("push/no-writes", versions(), frozen)
    pages = [row[1] for row in checks.trace(second) if row[2] == "page"]
    require("final/pages", pages, [0, 1, 1, 2, 3, 4, 5, 6])
    require("final/live", [row[1] for row in checks.trace(first) if row[2] == "page"], [1])
    return dict(kills=1, decisions=3, available=0, protected=2, openIssues=2, resolvedIssues=1,
                pages=pages)


def run(work, snapshot, digest, store, tokens, opening, live, rollback=False):
    """Keep build and fixture failures distinct from named behavioral failures."""
    with intake.compiled_host(work, environment=tokens | prior.updates.FEED | formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with intake.carried_database(host, snapshot, digest) as db, live(host) as first, \
                prior.external_service(host, HERE / "amendments.py", 8586, modules=(formats.HERE / "cartons.py",)) as second:
            try:
                result = exercise(host, db, store, tokens, first, second, opening, rollback)
            except prior.WrongObservation as failure:
                return failure.result
            return dict(kind="passed", **result)
