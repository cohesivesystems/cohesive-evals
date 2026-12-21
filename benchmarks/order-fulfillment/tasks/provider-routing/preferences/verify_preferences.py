"""Check provider choices only through public requests and the two private provider ledgers."""

import json

import qualify_routing as p1
from compensation import verify_compensation as release
from qualify_routing import INTENT, NORTH, SOUTH, reservation, v1
from race import verify_race as race


def configure(host, customers, *, switched=False):
    """Publish the trusted directory and permissions between host lifetimes."""
    snapshot = {
        "PartnerRoutes": {"A": SOUTH if switched else NORTH, "B": NORTH},
        "PartnerAlternates": {"A": [NORTH if switched else SOUTH]},
        "CustomerPreferences": {"blue": NORTH if switched else SOUTH, "green": NORTH, "old": "Retired"},
        "OrderCustomers": customers,
    }
    v1.command(host, "sh", "-ec", 'printf "%s" "$1" > appsettings.json', "settings", json.dumps(snapshot))


def admit(host, nodes, expected, order, provider, label, /, **extra):
    """Race clients, classify a wrong-account commit separately and verify the original intent."""
    v1.race(host, reservation(order), dict(INTENT, **extra))
    other = SOUTH if provider == NORTH else NORTH
    try:
        row = p1.committed(label, nodes[provider], expected[provider], order)
    except v1.WrongObservation:
        v1.equal(label + "/wrong-provider", len(expected[other]), len(v1.ledger(nodes[other])))
        raise
    expected[provider].append(row)
    p1.audit(nodes, expected, label)
    return row


def exercise(host, nodes, north, prior):
    """Issue opposite choices, deny an alternate, and change policy over a lost reply."""
    expected = {NORTH: north.copy(), SOUTH: []}
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="A"):
        p1.recover(host, nodes, expected, NORTH, "inherited")
        orders = {name: race.create(host) for name in (
            "north", "south", "blocked", "unknown", "anonymous", "unset", "lost", "changed", "default")}
    customers = {orders[name]: customer for name, customer in (
        ("north", "green"), ("south", "blue"), ("blocked", "blue"), ("unknown", "old"),
        ("unset", "amber"), ("lost", "blue"), ("changed", "blue"))}
    configure(host, customers)
    with v1.serve(host, site="A"):
        preferred = admit(host, nodes, expected, orders["south"], SOUTH, "preferred")
        p1.resolved(host, preferred, "preferred")
        for name in ("north", "anonymous", "unknown", "unset"):
            # Untrusted JSON must not supply the missing directory entry or override a real one.
            row = admit(host, nodes, expected, orders[name], NORTH, name,
                        customerId="blue", provider=SOUTH)
            p1.resolved(host, row, name)

    with v1.serve(host, site="B"):
        denied = admit(host, nodes, expected, orders["blocked"], NORTH, "restricted")
        p1.resolved(host, denied, "restricted")
        p1.resolved(host, preferred, "retained")

    with v1.serve(host, site="A"):
        p1.lose_next(nodes[SOUTH], len(expected[SOUTH]))
        lost = admit(host, nodes, expected, orders["lost"], SOUTH, "lost")
        p1.crash(host, lost[1])
    before = p1.audit(nodes, expected, "interrupted")
    v1.fault(nodes[SOUTH], False)
    # B no longer permits this order's original destination. Remove the customer as well.
    del customers[lost[1]]
    configure(host, customers, switched=True)
    with v1.serve(host, site="B"):
        p1.recover(host, nodes, expected, SOUTH, "recover")
        later = p1.attempts(nodes[SOUTH])[len(before[SOUTH]):]
        v1.equal("original-lookup", True, any(key == lost[0] for _, key in later))
        v1.equal("release-accepted", release.ACCEPTED, race.cancel(host, lost[1]))
        evidence = v1.within("release-original", lambda: release.observe(nodes[SOUTH]), lambda data: bool(data[0]))
        receipt = release.audit([lost], evidence)[lost[0]]
        release.finished(host, lost, receipt)

    with v1.serve(host, site="A"):
        p1.resolved(host, admit(host, nodes, expected, orders["changed"], NORTH, "changed"), "changed")
        p1.resolved(host, admit(host, nodes, expected, orders["default"], SOUTH, "default"), "default")
        release.finished(host, lost, receipt)
        for records in expected.values():
            for row in records:
                if row != lost:
                    p1.resolved(host, row, "unchanged")
        v1.equal("warehouse", prior, p1.retained(host))
    calls = p1.audit(nodes, expected, "final")
    release.audit([], release.observe(nodes[NORTH]))
    release.audit([lost], release.observe(nodes[SOUTH]))
    return dict(kind="passed", orders=len(orders), release=SOUTH,
                commitments={name: len(rows) for name, rows in expected.items()},
                attempts={name: len(log) for name, log in calls.items()})
