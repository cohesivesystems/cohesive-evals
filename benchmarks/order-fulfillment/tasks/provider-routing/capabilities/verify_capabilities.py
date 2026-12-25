"""Qualify P3 from public behavior and two independent accounts without consulting a reference model."""

import json
from unittest.mock import patch

import qualify_routing as p1
from compensation import verify_compensation as release
from preferences import verify_preferences as preferences
from qualify_routing import INTENT, NORTH, SOUTH, reservation, v1
from race import verify_race as race


def configure(host, orders, *, upgraded=False):
    """Replace the trusted directory between starts. Only the final snapshot can handle both services."""
    requirements = {
        "preferred": ["sealed"], "alternate": ["chilled"], "restricted": ["chilled"],
        "split": ["sealed", "chilled"], "unknown": ["Chilled"], "lost": ["chilled", "chilled"],
        "retry": ["chilled"], "missing": ["unknown"],
    }
    capabilities = {NORTH: ["sealed"], SOUTH: ["chilled"]}
    if upgraded:
        capabilities = {NORTH: ["chilled", "sealed"], SOUTH: []}
    config = {
        "PartnerRoutes": {"A": NORTH, "B": NORTH},
        "PartnerAlternates": {"A": [SOUTH]},
        "OrderCustomers": {orders[key]: "blue" for key in ("preferred", "ordinary", "restricted", "lost")},
        "CustomerPreferences": {"blue": SOUTH},
        "OrderRequirements": {orders.get(key, key): value for key, value in requirements.items()},
        "PartnerCapabilities": capabilities,
    }
    v1.command(host, "sh", "-ec", 'printf "%s" "$1" > appsettings.json', "settings", json.dumps(config))


def refuse(host, nodes, expected, order, label):
    """Require repeatable refusal, no pending row and no account traffic for this order."""
    route = reservation(order)
    payload = dict(INTENT, requirements=[], provider=SOUTH, customerId="blue")
    v1.equal(label + "/denied", [(409, None)] * 4, v1.simultaneous(lambda: v1.post(host, route, payload)))
    v1.equal(label + "/absent", 404, v1.app(host, route)[0])
    race.state(host, order, "Draft")
    # Permit background retries of earlier keys while rejecting any new key, even a lookup.
    p1.audit(nodes, expected, label + "/silent")


def exercise(host, nodes, north, prior):
    """Force choices, refusals and ambiguous acceptance with changed permissions and capabilities."""
    expected = {NORTH: north.copy(), SOUTH: []}
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="A"):
        p1.recover(host, nodes, expected, NORTH, "inherited")
        orders = {name: race.create(host) for name in (
            "preferred", "alternate", "ordinary", "restricted", "split", "unknown", "lost", "retry")}

    configure(host, orders)
    with v1.serve(host, site="A"):
        for label, account in (("preferred", NORTH), ("alternate", SOUTH), ("ordinary", SOUTH)):
            row = preferences.admit(host, nodes, expected, orders[label], account, label,
                                    requirements=["unknown"], provider=SOUTH)
            p1.resolved(host, row, label)
        refuse(host, nodes, expected, orders["split"], "split")
        refuse(host, nodes, expected, orders["unknown"], "unknown")
        v1.equal("missing", 404, v1.post(host, reservation("missing"), INTENT)[0])
        v1.equal("validation", 400, v1.post(host, reservation(orders["split"]), dict(INTENT, quantity=0))[0])

    with v1.serve(host, site="B"):
        refuse(host, nodes, expected, orders["restricted"], "restricted")
        refuse(host, nodes, expected, orders["retry"], "retry")
    with v1.serve(host, site="A"):
        p1.lose_next(nodes[SOUTH], len(expected[SOUTH]))
        lost = preferences.admit(host, nodes, expected, orders["lost"], SOUTH, "lost")
        p1.crash(host, lost[1])

    before = p1.audit(nodes, expected, "interrupted")
    v1.fault(nodes[SOUTH], False)
    # B has no eligible route for this order. Replays and returns must still find South.
    with v1.serve(host, site="B"):
        p1.recover(host, nodes, expected, SOUTH, "recover")
        later = p1.attempts(nodes[SOUTH])[len(before[SOUTH]):]
        v1.equal("original-account", True, any(key == lost[0] for _, key in later))
        refuse(host, nodes, expected, orders["retry"], "still-denied")

    configure(host, orders, upgraded=True)
    with v1.serve(host, site="A"):
        p1.resolved(host, lost, "lost-capability")
        v1.equal("return", release.ACCEPTED, race.cancel(host, lost[1]))
        evidence = v1.within("release-original", lambda: release.observe(nodes[SOUTH]), lambda data: bool(data[0]))
        receipt = release.audit([lost], evidence)[lost[0]]
        release.finished(host, lost, receipt)
        for label in ("split", "retry"):
            row = preferences.admit(host, nodes, expected, orders[label], NORTH, label)
            p1.resolved(host, row, label)

    with v1.serve(host, site="B"):
        release.finished(host, lost, receipt)
        for rows in expected.values():
            for row in rows:
                if row != lost:
                    p1.resolved(host, row, "retained")
        for label in ("restricted", "unknown"):
            v1.equal(label + "/no-late-admit", 404, v1.app(host, reservation(orders[label]))[0])
        v1.equal("warehouse", prior, p1.retained(host))
    calls = p1.audit(nodes, expected, "final")
    release.audit([], release.observe(nodes[NORTH]))
    release.audit([lost], release.observe(nodes[SOUTH]))
    return dict(kind="passed", orders=len(orders), release=SOUTH, readmitted=["split", "retry"],
                commitments={name: len(rows) for name, rows in expected.items()},
                attempts={name: len(log) for name, log in calls.items()})


def grade(work, archive, handoff, pin):
    """Use the established P1 restore, isolated ledgers and failure classification."""
    with patch.object(release, "exercise", exercise):
        return release.grade(work, archive, handoff, pin)
