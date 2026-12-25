"""Check cancellation against independent stock ledgers, including ambiguous reserve and release."""

import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import qualify_routing as p1
from qualify_routing import INTENT, NORTH, SOUTH, reservation, v1
from race import verify_race as race

HERE = Path(__file__).resolve().parent
PROVIDER = p1.external_service
ACCEPTED = (202, None)


def providers(host, script, port, *, modules=()):
    """Extend the P1 accounts in place while preserving independent storage."""
    entry = HERE / "release_provider.py"
    imports = [p1.HERE / "observed_provider.py"]
    if port == 8182:
        imports.append(entry)
        entry = HERE / "south_release.py"
    return PROVIDER(host, entry, port, modules=imports)


def observe(node):
    """Read committed receipts and attempted operations in one private snapshot."""
    script = """import json,sqlite3
with sqlite3.connect('/tmp/partner.sqlite') as db:
    db.execute("BEGIN")
    print(json.dumps([db.execute("SELECT * FROM releases ORDER BY rowid").fetchall(),
                      db.execute("SELECT * FROM release_calls ORDER BY rowid").fetchall()]))
"""
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script],
                                              text=True, timeout=10))


def fault(node, name, enabled):
    """Change only the evaluator's release fault marker."""
    action = "touch()" if enabled else "unlink()"
    script = f"from pathlib import Path; Path('/tmp/{name}').{action}"
    subprocess.run(["docker", "exec", node, "python", "-c", script], check=True, timeout=10)


def audit(expected, evidence):
    """Check full release identities and reject foreign lookups, stale references and extra commits."""
    rows, calls = evidence
    allowed = {row[0]: [row[1], row[4]] for row in expected}
    v1.equal("release-ledger", sorted([[key, *pair] for key, pair in allowed.items()]),
             sorted([row[:3] for row in rows]))
    for method, key, order, reference, status in calls:
        v1.equal("release-provider", True, key in allowed)
        if method == "POST":
            v1.equal("release-payload", allowed[key], [order, reference])
        v1.equal("release-protocol", True, status in (200, 201, 404, 503))
    return {key: receipt for key, _, _, receipt in rows}


def blocked(host, order):
    """Even while partner stock is unresolved, cancellation excludes further submission."""
    race.state(host, order, "Cancelled")
    v1.equal("blocked", (409, {"code": "OrderCancelled"}), v1.post(host, f"/orders/{order}/submit"))


def pending(host, row, confirmed):
    """Check repeated cancellation and reservation commands while the provider cannot reply."""
    order = row[1]
    v1.equal("cancel-retries", [ACCEPTED] * 4, v1.simultaneous(lambda: race.cancel(host, order)))
    blocked(host, order)
    route = reservation(order)
    v1.equal("retry", ACCEPTED, v1.post(host, route, INTENT))
    v1.equal("changed", 409, v1.post(host, route, dict(INTENT, quantity=1))[0])
    v1.equal("releasing", (200, dict(state="Releasing", reference=row[4] if confirmed else None,
                                    revision=int(confirmed))), v1.app(host, route))


def finished(host, row, receipt):
    """Require the opaque release receipt before any retry can prompt a repair."""
    order = row[1]
    route = reservation(order)
    expected = (200, dict(state="Released", reference=row[4], revision=2, releaseReference=receipt))
    v1.within("released", lambda: v1.app(host, route), lambda value: value == expected)
    blocked(host, order)
    v1.equal("cancel-complete", race.cancelled(order), race.cancel(host, order))
    v1.equal("closed-retry", ACCEPTED, v1.post(host, route, INTENT))
    v1.equal("closed-conflict", 409, v1.post(host, route, dict(INTENT, quantity=3))[0])
    v1.equal("stable", expected, v1.app(host, route))


def winner(key, cancellation, admission):
    """Replace the earlier refusal only when admission won the serialization race."""
    if admission == (409, None):
        v1.equal("cancel-first", race.cancelled(key), cancellation)
        return "cancel"
    v1.equal("admit-first", (ACCEPTED, ACCEPTED), (admission, cancellation))
    return "reserve"


def kill(host):
    """Cut execution without allowing the host to drain its deliveries."""
    v1.command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def exercise(host, nodes, north, prior):
    """Run P1 first, then force both orderings, two reply losses, a refusal and concurrent arrivals."""
    baseline = race.P1(host, nodes, north, prior)
    expected = {name: v1.ledger(node) for name, node in nodes.items()}
    legacy = north[0]
    p1.configure(host, SOUTH, NORTH)
    with v1.serve(host, site="A"):
        v1.equal("missing", 404, race.cancel(host, "never-created")[0])
        first = race.create(host)
        v1.equal("cancel-first", race.cancelled(first), race.cancel(host, first))
        race.assert_cancelled(host, first)

        # This commitment predates provider routing and has no new release metadata.
        fault(nodes[NORTH], "block-release", True)
        v1.equal("confirmed-cancel", ACCEPTED, race.cancel(host, legacy[1]))
        pending(host, legacy, True)
        v1.within("release-unavailable", lambda: observe(nodes[NORTH]),
                  lambda data: not data[0] and any(call[-1] == 503 for call in data[1]))
        p1.lose_next(nodes[SOUTH], len(expected[SOUTH]))
        order = p1.admit(host)
        row = p1.committed("reserve-lost", nodes[SOUTH], expected[SOUTH], order)
        expected[SOUTH].append(row)
        v1.equal("unknown-cancel", ACCEPTED, race.cancel(host, order))
        pending(host, row, False)
        v1.equal("no-blind-release", [[], []], observe(nodes[SOUTH]))
        kill(host)

    p1.configure(host, NORTH, SOUTH)
    fault(nodes[NORTH], "block-release", False)
    fault(nodes[SOUTH], "lose-release", True)
    v1.fault(nodes[SOUTH], False)
    with v1.serve(host, site="A"):
        lost = v1.within("release-lost", lambda: observe(nodes[SOUTH]), lambda data: bool(data[0]))
        receipt = audit([row], lost)[row[0]]
        pending(host, row, True)
        recovered = v1.within("legacy-return", lambda: observe(nodes[NORTH]), lambda data: bool(data[0]))
        stored = audit([legacy], recovered)[legacy[0]]
        finished(host, legacy, stored)
        kill(host)

    fault(nodes[SOUTH], "lose-release", False)
    cancelled = [first]
    released = [legacy]
    with v1.serve(host, site="A"):
        finished(host, row, receipt)
        v1.equal("release-reconciled", True, any(call[-1] == 200 for call in observe(nodes[SOUTH])[1]))
        active = race.create(host)
        v1.equal("submit", (200, dict(id=active, status="Submitted")), v1.post(host, f"/orders/{active}/submit"))
        v1.equal("admit-submitted", ACCEPTED, v1.post(host, reservation(active), INTENT))
        kept = p1.committed("submitted", nodes[NORTH], expected[NORTH], active)
        expected[NORTH].append(kept)
        p1.resolved(host, kept, "submitted")
        v1.equal("denied", race.BLOCKED, race.cancel(host, active))

        special = race.create(host)
        body = dict(sku="part\x00é", quantity=1)
        v1.equal("binary-admit", ACCEPTED, v1.post(host, reservation(special), body))
        rows = v1.within("binary-wire", lambda: v1.ledger(nodes[NORTH]),
                         lambda rows: len(rows) > len(expected[NORTH]))
        v1.equal("binary-intent", [special, body["sku"], 1], rows[-1][1:4])
        expected[NORTH].append(rows[-1])
        binary = dict(state="Reserved", reference=rows[-1][4], revision=1)
        with patch.object(race, "winner", winner):
            for _ in range(race.ROUNDS):
                key = race.create(host)
                if race.race(host, key) == "cancel":
                    race.assert_cancelled(host, key)
                    cancelled.append(key)
                else:
                    confirmed = p1.committed("concurrent", nodes[NORTH], expected[NORTH], key)
                    expected[NORTH].append(confirmed)
                    released.append(confirmed)
        v1.within("drain", lambda: observe(nodes[NORTH]), lambda data: len(data[0]) == len(released))

    with v1.serve(host, site="B"):
        for key in cancelled:
            race.assert_cancelled(host, key)
        receipts = audit(released, observe(nodes[NORTH]))
        for confirmed in released:
            finished(host, confirmed, receipts[confirmed[0]])
        finished(host, row, receipt)
        p1.resolved(host, kept, "still-held")
        race.state(host, active, "Submitted")
        v1.equal("binary-retry", ACCEPTED, v1.post(host, reservation(special), body))
        v1.equal("binary-conflict", 409, v1.post(host, reservation(special), dict(body, sku="part"))[0])
        v1.within("binary-receipt", lambda: v1.app(host, reservation(special)), lambda reply: reply == (200, binary))
        for account in (NORTH, SOUTH):
            for original in expected[account]:
                if original not in released and original != row and original[1] not in (special, active):
                    p1.resolved(host, original, "unrelated")
        v1.equal("warehouse", prior, p1.retained(host))
    p1.audit(nodes, expected, "restart")
    calls = {}
    for account, returns in ((NORTH, released), (SOUTH, [row])):
        evidence = observe(nodes[account])
        audit(returns, evidence)
        calls[account] = {method: sum(call[0] == method for call in evidence[1]) for method in ("GET", "POST")}
    return dict(kind="passed", p1=baseline, lostReplies=["reserve", "release"], kills=2,
                races=dict(cancel=len(cancelled)-1, reserve=len(released)-1),
                releaseAttempts=calls, releases={NORTH: len(released), SOUTH: 1}, retainedSubmitted=True, binarySku=True)


def grade(work, archive, handoff, pin):
    """Use the original upgrade procedure, failure classification and private fixture boundaries."""
    with patch.object(p1, "external_service", providers), patch.object(p1, "exercise", exercise):
        return p1.grade(work, archive, handoff, pin)
