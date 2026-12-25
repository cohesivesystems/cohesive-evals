"""Verify failover from private provider histories and public responses on a P3 cold handoff."""

import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "capabilities"))
import parent as p3
from parent import p1, p2
from qualify_routing import INTENT, NORTH, SOUTH, reservation, v1
from compensation import verify_compensation as release
from race import verify_race as race

DECLINED = (200, dict(state="Declined", reference=None, revision=1))


def account(host, script, port, *, modules=()):
    """Mount the same instrumented implementation for both independent accounts."""
    entry = HERE / "fallback_provider.py"
    dependencies = [p1.HERE / "observed_provider.py", release.HERE / "release_provider.py"]
    if port == 8182:
        dependencies.append(entry)
        entry = HERE / "alternate.py"
    return release.PROVIDER(host, entry, port, modules=dependencies)


def mode(node, value):
    """Change the private fault between operations without exposing controls to the candidate."""
    subprocess.run(["docker", "exec", node, "sh", "-ec",
                    'printf %s "$1" >/tmp/next-mode && mv /tmp/next-mode /tmp/response-mode', "mode", value],
                   check=True, timeout=10)


def history(node):
    """Read refusals and ordering evidence on the shared Linux monotonic clock."""
    script = """import json, sqlite3
with sqlite3.connect('/tmp/partner.sqlite') as db:
    db.execute('BEGIN')
    print(json.dumps([db.execute('SELECT * FROM refusals ORDER BY rowid').fetchall(),
                      db.execute('SELECT * FROM timeline ORDER BY rowid').fetchall()]))
"""
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script],
                                              text=True, timeout=10))


def configure(host, orders, switched=False):
    """Reverse permissions on restart. A previously eligible alternate must remain recoverable."""
    config = dict(PartnerRoutes={"A": NORTH, "B": SOUTH}, PartnerAlternates={"A": [SOUTH]},
                  PartnerCapabilities={NORTH: ["sealed"], SOUTH: []})
    if not switched:
        config.update(OrderCustomers={orders["reverse"]: "blue"}, CustomerPreferences={"blue": SOUTH},
                      OrderRequirements={orders["limited"]: ["sealed"]})
    v1.command(host, "sh", "-ec", 'printf "%s" "$1" > appsettings.json', "settings", json.dumps(config))


def declined(host, order):
    """Verify final refusal without a fabricated reservation or release receipt."""
    path = reservation(order)
    v1.within("declined", lambda: v1.app(host, path), lambda value: value == DECLINED)
    v1.equal("declined-replay", release.ACCEPTED, v1.post(host, path, INTENT))
    v1.equal("declined-conflict", 409, v1.post(host, path, dict(INTENT, quantity=1))[0])
    v1.equal("declined-cancel", race.cancelled(order), race.cancel(host, order))
    v1.equal("still-declined", DECLINED, v1.app(host, path))


def audit(nodes, accepted, refused, crossings):
    """Match each attempt to an allowed key and every cross-account call to an earlier proof."""
    traces = {}
    for name, node in nodes.items():
        v1.equal("ledger/" + name, accepted[name], v1.ledger(node))
        rows, traces[name] = history(node)
        v1.equal("refusals/" + name, refused[name], [row[1] for row in rows])
        for key, order, sku, quantity in rows:
            v1.equal("refused-intent", [INTENT["sku"], INTENT["quantity"]], [sku, quantity])
            if order in crossings:
                # Both accounts may refuse. Both must record the same wire key.
                _, other_key = crossings[order]
                v1.equal("same-key", other_key, key)
        allowed = [row[0] for row in accepted[name] + rows]
        v1.equal("distinct/" + name, len(allowed), len(set(allowed)))
        v1.equal("foreign/" + name, [], [op for _, op, key in traces[name] if key not in allowed])
    for order, (destination, key) in crossings.items():
        source = SOUTH if destination == NORTH else NORTH
        proofs = [t for t, op, k in traces[source] if op == "proof" and k == key]
        attempts = [t for t, op, k in traces[destination] if k == key and op != "proof"]
        v1.equal("proof-before-crossing/" + order, True, bool(proofs and attempts and min(proofs) < min(attempts)))


def exercise(host, nodes, north, prior):
    """Exercise both directions, ambiguous outcomes, account exclusion, exhaustion and cancellation."""
    first, second = nodes[NORTH], nodes[SOUTH]
    accepted = {NORTH: north.copy(), SOUTH: []}
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="A"):
        p1.recover(host, nodes, accepted, NORTH, "inherited")
        orders = {name: race.create(host) for name in
                  ("fallback", "ambiguous", "bad-key", "bad-code", "limited", "both", "reverse")}

    configure(host, orders)
    mode(first, "refuse")
    p1.lose_next(second, 0)
    with v1.serve(host, site="A"):
        order = orders["fallback"]
        v1.race(host, reservation(order), INTENT)
        winner = p1.committed("alternate-commit", second, [], order)
        accepted[SOUTH].append(winner)
        p1.crash(host, order)
    v1.fault(second, False)
    # Restart where South is not eligible for any new work with a seal.
    configure(host, dict(orders, limited=order))
    with v1.serve(host, site="A"):
        p1.resolved(host, winner, "alternate-recovery")
        mode(first, "offline")
        v1.equal("cancel", release.ACCEPTED, race.cancel(host, order))
        proof = v1.within("original-release", lambda: release.observe(second), lambda value: bool(value[0]))
        receipt = release.audit([winner], proof)[winner[0]]
        release.finished(host, winner, receipt)

    configure(host, orders)
    mode(first, "normal")
    p1.lose_next(first, len(north))
    with v1.serve(host, site="A"):
        order = orders["ambiguous"]
        v1.race(host, reservation(order), INTENT)
        hidden = p1.committed("primary-commit", first, north, order)
        accepted[NORTH].append(hidden)
        p1.crash(host, order)
    previous = len(p1.attempts(first))
    with v1.serve(host, site="B"):
        v1.within("primary-retry", lambda: p1.attempts(first),
                  lambda calls: any(k == hidden[0] for _, k in calls[previous:]))
        v1.equal("uncertain", (200, p1.PENDING), v1.app(host, reservation(order)))
        v1.fault(first, False)
        p1.resolved(host, hidden, "primary-recovery")

    with v1.serve(host, site="A"):
        for fault in ("bad-key", "bad-code"):
            order = orders[fault]
            mode(first, fault)
            before = len(p1.attempts(first))
            v1.race(host, reservation(order), INTENT)
            v1.within(fault, lambda: p1.attempts(first),
                      lambda calls: any(op == "POST" for op, _ in calls[before:]))
            v1.equal(fault + "/pending", (200, p1.PENDING), v1.app(host, reservation(order)))
            mode(first, "normal")
            row = p1.committed(fault + "/recovered", first, accepted[NORTH], order)
            accepted[NORTH].append(row)
            p1.resolved(host, row, fault)
        mode(first, "refuse")
        v1.race(host, reservation(orders["limited"]), INTENT)
        declined(host, orders["limited"])
        mode(second, "refuse")
        v1.race(host, reservation(orders["both"]), INTENT)
        declined(host, orders["both"])
        mode(first, "normal")
        mode(second, "lose-refusal")
        order = orders["reverse"]
        v1.race(host, reservation(order), INTENT)
        v1.within("hidden-refusal", lambda: history(second)[0], lambda rows: len(rows) == 2)
        p1.crash(host, order)

    configure(host, orders, switched=True)
    mode(second, "normal")
    with v1.serve(host, site="B"):
        reverse = p1.committed("reverse-commit", first, accepted[NORTH], order)
        accepted[NORTH].append(reverse)
        p1.resolved(host, reverse, "reverse")
        release.finished(host, winner, receipt)
        for label in ("limited", "both"):
            v1.equal("terminal/" + label, DECLINED, v1.app(host, reservation(orders[label])))
        v1.equal("warehouse", prior, p1.retained(host))
    refusals, _ = history(second)
    v1.equal("alternate-refusals", [orders["both"], order], [row[1] for row in refusals])
    both = refusals[0][0]
    audit(nodes, accepted, {NORTH: [orders[k] for k in ("fallback", "limited", "both")],
                            SOUTH: [orders["both"], order]},
          {winner[1]: (SOUTH, winner[0]), order: (NORTH, reverse[0]), orders["both"]: (SOUTH, both)})
    release.audit([], release.observe(first))
    release.audit([winner], release.observe(second))
    return dict(kind="passed", orders=len(orders), kills=3, alternateWins=[SOUTH, NORTH],
                declined=["limited", "both"], invalidProofs=["bad-key", "bad-code"],
                commitments={name: len(rows) for name, rows in accepted.items()}, release=SOUTH)


def grade(arm, work, handoff, pin):
    """Use P1's paired restore and failure classification with only the provider and schedule changed."""
    archive = handoff.parent / "single" if arm == "alchemy" else p1.TASKS / "payment/evidence" / arm
    with patch.object(p1, "external_service", account), patch.object(p1, "exercise", exercise):
        return p1.grade(work, archive, handoff, pin)
