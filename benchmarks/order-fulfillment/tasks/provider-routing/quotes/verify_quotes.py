"""Observe concurrency, selection, durable refusal and recovery using independent account histories."""

from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fallback"))
import verify_fallback as p4
from verify_fallback import INTENT, NORTH, SOUTH, p1, p2, p3, race, release, reservation, v1

WEST = "West"
ACCOUNTS = (NORTH, SOUTH, WEST)
# Explicit oracle, independent of all ranking implementations. Prices are whole-order cents.
# The first case uses the two old accounts, so every P4 parent can run the control.
CASES = {
    "price": ([(50, 160), (20, 325)], SOUTH),
    "reverse": ([(50, 320), (20, 140), (70, 220)], SOUTH),
    "tie": ([(20, 140), (20, 180), (20, 290)], WEST),
    "default": ([(20, 290), (20, 140), (40, 195)], NORTH),
    "late": ([(40, 160), (20, 250), (1, 1800)], SOUTH),
    "invalid": ([("wrong", 150), (0, 230), (30, 260)], WEST),
    "eligible": ([(25, 150), (10, 220), (1, 80)], SOUTH),
    "empty": ([(None, 150), (-1, 200), ("bad", 270)], None),
    "recover": ([(80, 145), (40, 170), (10, 240)], SOUTH),
}


@contextmanager
def account(host, script, port, *, modules=()):
    """Use P4's isolated per-account service helper for all three ports."""
    dependencies = [p1.HERE / "observed_provider.py", release.HERE / "release_provider.py",
                    p4.HERE / "fallback_provider.py", HERE / "quote_provider.py"]
    with tempfile.TemporaryDirectory() as root:
        entry = Path(root) / "serve_quotes.py"
        entry.write_text(f"from quote_provider import run\nrun({port})\n")
        with release.PROVIDER(host, entry, port, modules=dependencies) as node:
            yield node


def offers(node, table):
    """Set private account offers atomically before starting the application."""
    subprocess.run(["docker", "exec", node, "sh", "-ec", 'printf %s "$1" >/tmp/offers', "offers",
                    json.dumps(table)], check=True, timeout=10)


def quotes(node):
    """Read raw request bodies and shared monotonic timestamps from the private ledger."""
    script = """import json, sqlite3
with sqlite3.connect('/tmp/partner.sqlite') as db:
    print(json.dumps([[json.loads(b), s, r] for b,s,r in db.execute('SELECT * FROM quotes ORDER BY rowid')]))
"""
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script],
                                              text=True, timeout=10))


def configure(host, ids, *, two=False):
    """Enable price comparison only for these orders, with one excluded account and sticky preferences."""
    config = dict(PartnerRoutes={"A": NORTH, "B": NORTH}, PartnerAlternates={"A": [SOUTH] if two else [SOUTH, WEST]},
                  QuoteOrders=list(ids.values()), PartnerCapabilities={NORTH: ["seal"], SOUTH: ["seal"]},
                  OrderCustomers={ids[k]: k for k in ("price", "tie", "eligible")},
                  CustomerPreferences={"price": NORTH, "tie": WEST, "eligible": WEST},
                  OrderRequirements={ids["eligible"]: ["seal"]})
    v1.command(host, "sh", "-ec", 'printf "%s" "$1" > appsettings.json', "settings", json.dumps(config))


def check_round(label, order, logs, first_call):
    """Reject sequential quotes, early reservation, wrong audiences, leaked fields and waiting for a straggler."""
    audience = ACCOUNTS[:2] if label in ("price", "eligible") else ACCOUNTS
    starts, ends = [], []
    for name, rows in logs.items():
        matches = [(body, start, end) for body, start, end in rows if body.get("orderId") == order]
        v1.equal(label + "/count/" + name, int(name in audience), len(matches))
        for body, start, end in matches:
            v1.equal(label + "/wire", dict(INTENT, orderId=order), body)
            starts.append(start)
            if label != "late" or name != WEST:
                v1.equal(label + "/ready", True, end is not None)
                ends.append(end)
    v1.equal(label + "/overlap", True, max(starts) < min(ends))
    if first_call is not None:
        v1.equal(label + "/before-reserve", True, max(ends) <= first_call)
        if label == "late":
            # Allow local dispatch overhead without letting a client await the 1.8 s response.
            elapsed = (first_call - min(starts)) / 1_000_000
            v1.equal("late/common-window", True, 530 <= elapsed < 1200)


def exercise(host, nodes, north, prior):
    """Run the two-account control before upgrading the fixture to three accounts."""
    with account(host, None, 8183) as west:
        return run(host, dict(nodes, West=west), north, prior)


def run(host, nodes, north, prior):
    """Grade placement, attempts and the original reservation across a hard restart."""
    accepted = {NORTH: north.copy(), SOUTH: [], WEST: []}
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="A"):
        p1.recover(host, nodes, accepted, NORTH, "inherited")
        ids = {name: race.create(host) for name in CASES}
    for index, name in enumerate(ACCOUNTS):
        node = nodes[name]
        offers(node, {ids[label]: terms[index] for label, (terms, _) in CASES.items() if index < len(terms)})
    keys = {}
    west = nodes[WEST]
    for two in (True, False):
        configure(host, ids, two=two)
        with v1.serve(host, site="A"):
            for label, (_, winner) in CASES.items():
                if two != (label == "price"):
                    continue
                order = ids[label]
                if label == "recover":
                    p4.mode(west, "refuse")
                    p1.lose_next(nodes[SOUTH], len(accepted[SOUTH]))
                v1.race(host, reservation(order), dict(INTENT, provider=NORTH, priceCents=1))
                if two:
                    v1.within("price/decision", lambda: len(v1.ledger(nodes[NORTH])) + len(v1.ledger(nodes[SOUTH])),
                              lambda count: count > len(north))
                    v1.equal("price/wrong-provider", len(north), len(v1.ledger(nodes[NORTH])))
                if winner is None:
                    p4.declined(host, order)
                    continue
                row = p1.committed(label, nodes[winner], accepted[winner], order)
                accepted[winner].append(row)
                keys[label] = row[0]
                if label == "recover":
                    p1.crash(host, order)
                else:
                    p1.resolved(host, row, label)
    original = {name: quotes(node) for name, node in nodes.items()}
    for node in nodes.values():
        offers(node, {order: [1, 0] for order in ids.values()})
    p4.mode(west, "offline")
    before = {name: len(p4.history(node)[1]) for name, node in nodes.items()}
    v1.fault(nodes[SOUTH], False)
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="B"):
        p1.resolved(host, row, "recover/original")
        v1.equal("cancel", release.ACCEPTED, race.cancel(host, row[1]))
        proof = v1.within("release", lambda: release.observe(nodes[SOUTH]), lambda value: bool(value[0]))
        release.finished(host, row, release.audit([row], proof)[row[0]])
        v1.equal("warehouse", prior, p1.retained(host))
    traces = {}
    for name, node in nodes.items():
        v1.equal("ledger/" + name, accepted[name], v1.ledger(node))
        release.audit([row] if name == SOUTH else [], release.observe(node))
        refusals, traces[name] = p4.history(node)
        v1.equal("refusal/" + name, [[row[0], row[1], INTENT["sku"], INTENT["quantity"]]] if name == WEST else [], refusals)
        allowed = {r[0] for r in accepted[name] + refusals}
        v1.equal("foreign/" + name, [], [op for _, op, key in traces[name] if key not in allowed])
        later = [op for _, op, key in traces[name][before[name]:] if key == row[0]]
        if name == SOUTH:
            v1.equal("resume/winner", True, bool(later) and set(later) == {"GET"})
        else:
            v1.equal("resume/" + name, [], later)
        after = quotes(node)
        v1.equal("no-requote/" + name, len(original[name]), len(after))
        v1.equal("unknown-order/" + name, [], [b for b, _, _ in after if b.get("orderId") not in ids.values()])
    first = min(t for t, _, key in traces[SOUTH] if key == row[0])
    v1.equal("refusal-before-crossing", True, any(t < first and op == "proof" and key == row[0]
                                                for t, op, key in traces[WEST]))
    for label, order in ids.items():
        times = [t for calls in traces.values() for t, _, key in calls if key == keys.get(label)]
        check_round(label, order, original, min(times) if times else None)
    return dict(kind="passed", orders=len(ids), winners={label: winner for label, (_, winner) in CASES.items()},
                quotes={name: len(rows) for name, rows in original.items()}, restartedAt=SOUTH, releasedAt=SOUTH)


def grade(arm, work, handoff, pin):
    """Run the P5 fixture on the same P1 restore used by P4."""
    with patch.object(p4, "account", account), patch.object(p4, "exercise", exercise):
        return p4.grade(arm, work, handoff, pin)
