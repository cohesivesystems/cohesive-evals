"""Grade the same public timeline across three C1 parents without reading candidate storage."""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-coverage"))
import qualify_coverage as i8
from grade_release import command, serve
from intake_checks import request, require

i7 = i8.i7
first = i7.formats.backfill.checks
OP = "ACTIVITY_A"
CLOCK = i8.NOW + 600


def dispatch():
    """Extend the dispatch-only manifest, keeping retries out of the distinct count oracle."""
    document = i8.manifest()
    pages = [("six/?", [6]), ("seven&", [7]), ("retry+", [7, 6]), ("omit=8", [8]), ("equal#9", [9])]
    for index, (after, revisions) in enumerate(pages):
        document[i8.POST].append(dict(after=after, changes=[
            dict(externalId="ext-17", revision=r, publishedAt=CLOCK - 300 + index * 60) for r in revisions
        ]))
    return document


def coverage(host, tokens, gate):
    """Compare independent expected positions, ages, the other feed and the three retained repairs."""
    processed, lag = [(8, 300), (9, 240), (10, 120), (10, 120), (11, 60), (12, 0)][gate]
    expected = i8.oracle.expected(i8.POST, 10, CLOCK) | dict(
        announced=12, processed=processed, covered=processed, through=processed, lagSeconds=lag)
    for partner, report in [(i8.GET, i8.oracle.expected(i8.GET, 2, CLOCK)), (i8.POST, expected)]:
        require(f"coverage/{gate}/{partner}", request(host, tokens[OP], f"/partners/{partner}/coverage"), (200, report))
    for key, revision in ((17, 3), (18, 2), (19, 1)):
        route = f"/partners/partner-b/issues/ext-{key}/{revision}"
        require(f"issue/{gate}/{key}", request(host, tokens[OP], route), (200, i7.checks.issue(key, revision, True)))


def assign(host, token, route, warehouse):
    """Post an assignment with forged actor hints. Only the credential determines ownership."""
    args = ["curl", "-qsS", "--max-time", "8", "-o", "/dev/null", "-w", "%{http_code}",
            "-H", "Content-Type: application/json", "-H", "X-Actor: forged",
            "-d", json.dumps(dict(warehouse=warehouse, protectedBy="forged"))]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    return int(command(host, *args, "http://127.0.0.1:5088" + route).stdout)


def balances(host, tokens, keys, revision, quantity):
    """Observe both origins, order balances and local reservation quantities on the same stock."""
    for partner, version, units in ((i8.GET, 2, 2), (i8.POST, revision, quantity)):
        key = keys[partner]
        order = i7.oracle.path(key)
        require(f"{partner}/origin", request(host, tokens[OP], order + "/origin"),
                (200, dict(orderId=key, partner=partner, externalId="ext-17", revision=version)))
        require(f"{partner}/order", request(host, tokens[OP], order + "/shipping"),
                (200, dict(id=key, status="Submitted", held=False, remaining=units, released=0)))
        status, body = request(host, tokens[OP], order + "/details")
        require(f"{partner}/details", status, 200)
        require(f"{partner}/local", [(r["sku"], r["quantity"], r["availableStock"]) for r in body["reservations"]],
                [("sample-stock", units, 2 - quantity)])


def dates(host, tokens, order, note, *, mixed=False):
    """Keep the pre-upgrade date decision independent of a simultaneous warehouse decision."""
    require("delivery", request(host, tokens[OP], order + "/delivery"),
            (200, dict(requestedShipDate="2027-02-02", protectedBy="operator-a", deliveryNote=note)))
    for version, day in [(5, "03"), (7, "04")]:
        decision = i7.oracle.decision("2027-02-" + day, "2027-02-02", "operator-a")
        expected = (200, decision) if version == 5 or mixed else (404, None)
        require(f"date/{version}", request(host, tokens[OP], order + f"/decisions/{version}"), expected)


def exercise(host, runtime, tokens, keys):
    """Keep one continuous upgraded database through a mixed amendment, cold restart and retries."""
    order = i7.oracle.path(keys[i8.POST])
    route = order + "/warehouse"
    other = i7.oracle.path(keys[i8.GET]) + "/warehouse"
    decision = route + "/decisions/7"
    skipped = dict(field="warehouse", reason="ManualOverride", requested="east",
                   retained="central", protectedBy="operator-b")
    default = dict(warehouse="east", protectedBy="")

    def check(gate, revision, place, actor, note):
        """Bind expected facts to the schedule rather than any observed application projection."""
        require(f"assignment/{gate}", request(host, tokens[OP], route),
                (200, dict(warehouse=place, protectedBy=actor)))
        require("other/source", request(host, tokens[OP], other), (200, default))
        require("other/history", request(host, tokens[OP], other + "/decisions/7"), (404, None))
        require(f"blocked/{gate}", request(host, tokens[OP], decision),
                (200, skipped) if gate >= 2 else (404, None))
        for absent in (5, 6, 8, 9):
            require(f"absent/{absent}", request(host, tokens[OP], route + f"/decisions/{absent}"), (404, None))
        dates(host, tokens, order, note, mixed=gate >= 2)
        balances(host, tokens, keys, revision, 1 if gate >= 2 else 2)
        coverage(host, tokens, gate)

    with i7.live(host) as get, i7.external_service(host, HERE / "changes.py", 8586,
                                                 modules=(i7.formats.HERE / "cartons.py",)) as post:
        with serve(host, runtime=runtime):
            first.await_event(host, get, "get", ["live", 2, "idle"], 2)
            i7.checks.await_idle(host, post, "resume", 0)
            missing = "/orders/absent/warehouse"
            for who, status in i7.oracle.TRUST:
                for target in (route, missing):
                    require("access/read", request(host, tokens.get(who), target)[0], status)
                    require("access/write", assign(host, tokens.get(who), target, "west"), status)
                    require("access/history", request(host, tokens.get(who), target + "/decisions/7")[0], status)
            require("missing/read", request(host, tokens[OP], missing)[0], 404)
            require("missing/set", assign(host, tokens[OP], missing, "west"), 404)
            require("invalid", assign(host, tokens[OP], route, "bogus"), 400)
            check(0, 5, "east", "", "Side entrance")
            i7.checks.await_idle(host, post, "first", 1, gate=0)
            check(1, 6, "west", "", "Side entrance")
            require("protect", assign(host, tokens["ACTIVITY_B"], route, "central"), 204)
            check(1, 6, "central", "operator-b", "Side entrance")
            i7.checks.await_idle(host, post, "mixed", 2, gate=1)
            check(2, 7, "central", "operator-b", "North door")
            require("reassign", assign(host, tokens[OP], route, "west"), 204)
            check(2, 7, "west", "operator-a", "North door")
        start = len(first.trace(post))
        with serve(host, runtime=runtime):
            i7.checks.await_idle(host, post, "restart", 2, start)
            check(2, 7, "west", "operator-a", "North door")
            for gate, version, note in [(3, 7, "North door"), (4, 8, "Ramp"), (5, 9, "Ramp")]:
                i7.checks.await_idle(host, post, "continued", gate, start, gate - 1)
                check(gate, version, "west", "operator-a", note)
            i7.formats.checks.check_source("post", first.trace(post), "cartons", 0, 5)
            i7.formats.checks.check_source("get", first.trace(get), "live", 2, 0)
    return dict(kind="passed", warehouseDecision=skipped, lastRevision=9, through=12,
                restart=True, checkedPages=5, freeUnits=1)
