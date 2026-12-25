"""Independent I2 assertions over operator reads, physical counts and the private source trace."""

from dataclasses import dataclass
import json
from pathlib import Path
import sys
from urllib.parse import quote

# Load the same HTTP, history and observation checks used to qualify the two I1 parents.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-orders"))
import qualify_intake
from intake_checks import FIRST_ORDER, STOCK, check_history, request, require, submit

A = ("partner-a", "ext-17")
B = ("partner-b", "ext-17")
NEW = (("partner-a", "ext-18"), ("partner-a", "ext-19"))


@dataclass(frozen=True)
class Checkpoint:
    """Expected warehouse facts once the source has reached an idle cursor."""

    name: str
    cursor: int
    revision: int
    quantity: int
    available: int


# Deliberately independent of the provider's records, token strings and grouping.
OPENING = Checkpoint("existing", 0, 1, 2, 3)
STEPS = (
    Checkpoint("overlap", 2, 1, 2, 1),
    Checkpoint("increase", 3, 2, 3, 0),
    Checkpoint("stale", 4, 2, 3, 0),
    Checkpoint("decrease", 5, 3, 1, 2),
)
BALANCES = (7, 5, 3, 2, 1, 0, 2)


def check_progress(step, trace):
    """Require every page and two subsequent idle polls. A repeated fetch is harmless."""
    positions = [item["index"] for item in trace]
    require(step.name + "/resume", positions, sorted(positions))
    served = {item["index"] for item in trace if not item["idle"]}
    require(step.name + "/pages", sorted(served), list(range(step.cursor)))
    idle = sum(item == dict(index=step.cursor, idle=True) for item in trace)
    require(step.name + "/poll-again", idle >= 2, True)


def check_stock(step, rows, previous):
    """Check the full inventory activity and bind only independently generated change IDs."""
    size = 2 if step == OPENING else 3 + step.revision
    require(step.name + "/stock-count", len(rows) if isinstance(rows, list) else None, size)
    require(step.name + "/stock-prefix", rows[:len(previous)], previous)
    ids = []
    for index, row in enumerate(rows):
        attribution = row.get("attribution") if isinstance(row, dict) else None
        change = attribution.get("changeId") if isinstance(attribution, dict) else None
        require(step.name + "/change-id", isinstance(change, str) and bool(change.strip())
                and change not in ids and change != "forged", True)
        ids.append(change)
        action = dict(actor="partner-b" if index == 1 else "partner-a", source="partner",
                      operation="submit-order" if index < 4 else "amend-order", changeId=change)
        summary = f"Available {BALANCES[index]} → {BALANCES[index + 1]}"
        require(f"{step.name}/stock-{index}", row, dict(summary=summary, attribution=action))
    return ids[4:]


def verify(step, read, keys, counts, prior_ids, previous_stock):
    """Check all new IDs against fixed source identities. Return the stable keys and activity prefix."""
    expected = {A: (step.revision, step.quantity), B: (1, 2)}
    if step != OPENING:
        expected.update({source: (1, 1) for source in NEW})
    require(step.name + "/effects", counts, (len(expected), len(expected), step.available))
    require(step.name + "/keys", len(keys), len(expected))
    stock = read(STOCK + "/activity")
    changes = check_stock(step, stock, previous_stock)
    inventory = read(STOCK)
    require(step.name + "/available", inventory.get("available") if isinstance(inventory, dict) else None,
            step.available)
    ids = {}
    for key in sorted(keys):
        path = "/orders/" + quote(key, safe="")
        origin = read(path + "/origin")
        source = (origin.get("partner"), origin.get("externalId")) if isinstance(origin, dict) else None
        require(step.name + "/source", source is not None and all(isinstance(x, str) for x in source)
                and source in expected and source not in ids, True)
        ids[source] = key
        partner, external = source
        revision, quantity = expected[source]
        label = f"{step.name}/{partner}/{external}"
        if source in prior_ids:
            require(label + "/identity", key, prior_ids[source])
        require(label + "/origin", origin,
                dict(orderId=key, partner=partner, externalId=external, revision=revision))
        shipping = dict(id=key, status="Submitted", held=False, remaining=quantity, released=0)
        require(label + "/shipping", read(path + "/shipping"), shipping)
        details = read(path + "/details")
        rows = details.get("reservations") if isinstance(details, dict) else None
        require(label + "/count", len(rows) if isinstance(rows, list) else None, 1)
        require(label + "/reservation-object", isinstance(rows[0], dict), True)
        require(label + "/reservation", [rows[0].get(k) for k in ("sku", "quantity", "availableStock")],
                ["sample-stock", quantity, step.available])

        opening = dict(status="Submitted", held=False, remaining=1 if source in NEW else 2,
                       released=0, cancelled=0)
        edits = []
        activity = []
        if source == A:
            for change, (units, summary) in zip(changes, [(3, "Remaining 2 → 3"), (1, "Remaining 3 → 1")]):
                edits.append((dict(opening, remaining=units), summary))
                attribution = dict(actor="partner-a", source="partner", operation="amend-order", changeId=change)
                activity.append(dict(summary=summary, attribution=attribution))
        check_history(label, (200, read(path + "/history")), key, opening, edits)
        require(label + "/activity", read(path + "/activity"), activity)
    return ids, stock


def observe(host, db, layout, operator, baseline, step, prior_ids, previous_stock):
    """Use the inherited physical layout only to enumerate new IDs and count destination effects."""
    def read(path):
        """Return an authenticated response body or fail at its exact HTTP observation."""
        status, body = request(host, operator, path)
        require(step.name + path, status, 200)
        return body

    before, reservations = baseline
    keys = order_keys(db, layout)
    require(step.name + "/inherited", before <= keys, True)
    orders, total, available = qualify_intake.counts(db, layout)
    counts = orders - len(before), total - reservations, available
    return verify(step, read, keys - before, counts, prior_ids, previous_stock)


def order_keys(db, layout):
    """Read opaque IDs from the database, independently of candidate discovery or filtering."""
    query = "SELECT COALESCE(json_agg({key}), '[]') FROM {orders}".format(**layout)
    return set(json.loads(qualify_intake.scalar(db, query)))


def business_versions(db, layout):
    """Detect stale writes to the three business tables while allowing independent cursor progress."""
    # Fixed I1 identifiers only. xmin changes even for an UPDATE that sets a field to itself.
    selects = [
        f"SELECT '{name}', xmin::text, to_jsonb(t)::text FROM {layout[name]} t"
        for name in ("orders", "reservations", "inventory")
    ]
    rows = " UNION ALL ".join(selects)
    return qualify_intake.scalar(db, f"SELECT md5(json_agg(r ORDER BY r)::text) FROM ({rows}) r")


def check_push(host, partner, original):
    """A later amendment never authorizes a different revision-one payload on the push route."""
    require("push/replay", submit(host, partner, FIRST_ORDER), (200, original))
    require("push/conflict", submit(host, partner, dict(FIRST_ORDER, quantity=3))[0], 409)


def check_updates(host, db, layout, operator, partner, baseline, original, opening, poll):
    """Grade an active I2 host. The private poll callback releases one batch and waits for idle."""
    # Record OPENING on I1 before starting the host with polling enabled.
    ids, stock = opening
    require("existing/receipt", original, dict(orderId=ids[A], partner=A[0], externalId=A[1], revision=1))
    for step in STEPS:
        before = business_versions(db, layout)
        check_progress(step, poll(step.cursor))
        if step.name == "stale":
            require("stale/no-writes", business_versions(db, layout), before)
        ids, stock = observe(host, db, layout, operator, baseline, step, ids, stock)
        if step.name in ("increase", "decrease"):
            committed = business_versions(db, layout)
            check_push(host, partner, original)
            require(step.name + "/push-no-writes", business_versions(db, layout), committed)
            observe(host, db, layout, operator, baseline, step, ids, stock)
