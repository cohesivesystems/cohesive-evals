"""I5 observes the source traces, physical warehouse and public timelines independently."""

from pathlib import Path
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-recovery"))
import recovery_checks as recovery
from grade_release import serve
from intake_checks import STOCK, check_history, request, require, verify_order

checks = recovery.checks
prior = recovery.prior
intake = recovery.intake
A = "partner-a"
B = "partner-b"

# Expected individual units and actors, fixed independently of the partner's carton data.
BALANCES = (7, 5, 3, 2, 0, 2, 5, 3)
ACTORS = (A, B, A, B, A, B, B)
UNITS = {A: (2, 3, 1), B: (2, 4, 1)}
CHECKPOINTS = {
    "upgrade": (2, 1, 3),
    "cartons": (2, 2, 4),
    "continued": (3, 2, 5),
    "tail": (3, 3, 7),
}


def check_source(label, rows, stream, start, pages):
    """Check the first token, every nonempty response and all idle polls for one host lifetime."""
    position = start
    require(label + "/start", recovery.positions(rows, stream)[:1], [start])
    for name, index, kind in rows:
        require(label + "/cursor", [name, index], [stream, position])
        require(label + "/protocol", kind in ("idle", "page"), True)
        if kind == "page":
            position += 1
    require(label + "/pages", position, start + pages)
    require(label + "/idle", rows[-1], [stream, position, "idle"])


def stock_activity(label, rows, prefix, count):
    """Verify the whole stock ledger and return correlation IDs keyed by event index."""
    require(label + "/stock-count", len(rows), count)
    require(label + "/prefix", rows[:len(prefix)], prefix)
    seen = []
    for index, row in enumerate(rows):
        change = (row.get("attribution") or {}).get("changeId")
        require(label + "/unique", isinstance(change, str) and bool(change) and change not in seen + ["forged"], True)
        seen.append(change)
        action = "submit-order" if index in (0, 1, 6) else "amend-order"
        expected = dict(actor=ACTORS[index], source="partner", operation=action, changeId=change)
        summary = f"Available {BALANCES[index]} → {BALANCES[index + 1]}"
        require(label + "/actor", row, dict(summary=summary, attribution=expected))
    return seen


def observe(label, host, db, layout, tokens, baseline, ids, prefix):
    """Require each owner's original order, exact stock deltas, history and reservation."""
    a, b, events = CHECKPOINTS[label]
    available = BALANCES[events]
    operator = tokens["ACTIVITY_A"]

    def read(path):
        """Only successful public reads provide observations."""
        status, body = request(host, operator, path)
        require(label + path, status, 200)
        return body

    for owner, revision in ((B, b), (A, a)):
        key = ids[(owner, "ext-17")]
        path = "/orders/" + quote(key, safe="")
        require(label + "/owner", read(path + "/origin"),
                dict(orderId=key, partner=owner, externalId="ext-17", revision=revision))
        units = UNITS[owner][revision - 1]
        require(label + "/units", read(path + "/shipping"),
                dict(id=key, status="Submitted", held=False, remaining=units, released=0))
        rows = read(path + "/details")["reservations"]
        require(label + "/reservation", [[r["sku"], r["quantity"], r["availableStock"]] for r in rows],
                [["sample-stock", units, available]])

    before, reservations = baseline
    total = 3 if label == "tail" else 2
    require(label + "/effects", intake.counts(db, layout), (len(before) + total, reservations + total, available))
    keys = prior.order_keys(db, layout)
    existing = before | set(ids.values())
    require(label + "/preserved", existing <= keys and len(keys - existing) == total - 2, True)
    if total == 3:
        key, = keys - existing
        origin = dict(orderId=key, partner=B, externalId="ext-18", revision=1)
        verify_order(host, operator, "/orders/" + quote(key, safe=""), origin, 2, 3)

    rows = read(STOCK + "/activity")
    changes = stock_activity(label, rows, prefix, events)
    for owner, revision, indices in ((A, a, (2, 4)), (B, b, (3, 5))):
        key = ids[(owner, "ext-17")]
        path = "/orders/" + quote(key, safe="")
        opening = dict(status="Submitted", held=False, remaining=2, released=0, cancelled=0)
        edits = []
        actions = []
        for index in range(1, revision):
            old, new = UNITS[owner][index - 1:index + 1]
            summary = f"Remaining {old} → {new}"
            edits.append((dict(opening, remaining=new), summary))
            attribution = dict(actor=owner, source="partner", operation="amend-order",
                               changeId=changes[indices[index - 1]])
            actions.append(dict(summary=summary, attribution=attribution))
        check_history(label + "/" + owner, request(host, operator, path + "/history"), key, opening, edits)
        require(label + "/correlation", read(path + "/activity"), actions)
        prior.check_push(host, tokens[owner.replace("-", "_")],
                         dict(orderId=key, partner=owner, externalId="ext-17", revision=1))
    return rows


def exercise(host, db, layout, tokens, sites, seeded):
    """Keep both providers alive while replacing the app. Advance one partner at a time."""
    primary, cartons = sites
    baseline, _, (ids, stock) = seeded
    with serve(host):
        checks.await_event(host, primary, "upgrade/live", ["live", 1, "idle"], 2)
        checks.await_event(host, cartons, "upgrade/second", ["cartons", 0, "idle"], 2)
        stock = observe("upgrade", host, db, layout, tokens, baseline, ids, stock)
        checks.await_event(host, cartons, "cartons/poll", ["cartons", 1, "idle"], 2, "cartons-0")
        stock = observe("cartons", host, db, layout, tokens, baseline, ids, stock)
        versions = prior.business_versions(db, layout)
        recovery.stop(host)

    first = checks.trace(primary)
    second = checks.trace(cartons)
    check_source("upgrade/first", first, "live", 1, 0)
    check_source("upgrade/second", second, "cartons", 0, 1)
    with serve(host):
        checks.await_event(host, primary, "resume/first", ["live", 1, "idle"], len(first) + 2)
        idle = ["cartons", 1, "idle"]
        rows = checks.await_event(host, cartons, "resume/second", idle, second.count(idle) + 2)
        check_source("resume/second", rows[len(second):], "cartons", 1, 0)
        checks.await_event(host, cartons, "replay/poll", ["cartons", 2, "idle"], 2, "cartons-1")
        require("replay/no-writes", prior.business_versions(db, layout), versions)
        checks.await_event(host, primary, "continued/poll", ["live", 2, "idle"], 2, "live-1")
        stock = observe("continued", host, db, layout, tokens, baseline, ids, stock)
        checks.await_event(host, cartons, "tail/poll", ["cartons", 3, "idle"], 2, "cartons-2")
        observe("tail", host, db, layout, tokens, baseline, ids, stock)
    live = checks.trace(primary)[len(first):]
    boxes = checks.trace(cartons)[len(second):]
    check_source("continued/first", live, "live", 1, 1)
    check_source("continued/second", boxes, "cartons", 1, 2)
    return dict(checkpoints=list(CHECKPOINTS), restart=[live[0][1], boxes[0][1]],
                pages=[[r[1] for r in rows if r[2] == "page"] for rows in (first, second, live, boxes)])
