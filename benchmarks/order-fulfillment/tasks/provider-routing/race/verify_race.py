"""Black-box adjudication of draft cancellation, external commitments and retained admission."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import qualify_routing as routing
from qualify_routing import INTENT, NORTH, SOUTH, reservation, v1

P1 = routing.exercise
BLOCKED = (409, {"code": "OrderNotCancellable"})
ROUNDS = 8


def create(host):
    """Return an independently created, observed draft order ID."""
    status, order = v1.post(host, "/orders")
    v1.equal("draft-created", 201, status)
    key = order["id"]
    state(host, key, "Draft")
    return key


def state(host, key, status):
    """Check the whole public order representation after a decision."""
    v1.equal("order/" + status, (200, dict(id=key, status=status)), v1.app(host, "/orders/" + key))


def cancel(host, key):
    """Send the inherited bodyless cancellation command."""
    return v1.post(host, f"/orders/{key}/cancel")


def cancelled(key):
    """Return the exact successful cancellation response for an order."""
    return 200, dict(id=key, status="Cancelled")


def assert_cancelled(host, key):
    """A cancelled draft remains cancelled with no reservation even after another attempt."""
    state(host, key, "Cancelled")
    v1.equal("repeat-cancel", cancelled(key), cancel(host, key))
    v1.equal("cancel-first/refuse", (409, None), v1.post(host, reservation(key), INTENT))
    v1.equal("cancel-first/absent", 404, v1.app(host, reservation(key))[0])


def winner(key, cancellation, admission):
    """Only the two serial outcomes are legal. Transport and double-refusal failures cannot win."""
    pair = cancellation, admission
    if pair == (cancelled(key), (409, None)):
        return "cancel"
    v1.equal("one-winner", (BLOCKED, (202, None)), pair)
    return "reserve"


def race(host, key):
    """Release two independent HTTP clients together without inferring commit order from timing."""
    gate = Barrier(2, timeout=5)

    def send(operation, *args):
        """Release both calls together and propagate HTTP failures."""
        gate.wait()
        return operation(*args)

    with ThreadPoolExecutor(max_workers=2) as clients:
        left = clients.submit(send, cancel, host, key)
        right = clients.submit(send, v1.post, host, reservation(key), INTENT)
        return winner(key, left.result(), right.result())


def check_reserved(host, row):
    """A confirmed provider commitment excludes cancellation and preserves its one receipt."""
    v1.equal("reserved-first/refuse", BLOCKED, cancel(host, row[1]))
    state(host, row[1], "Draft")
    routing.resolved(host, row, "confirmed")


def exercise(host, nodes, north, prior):
    """Extend a complete unchanged P1 run with ordered decisions, contention and two restarts."""
    baseline = P1(host, nodes, north, prior)
    expected = {name: v1.ledger(node) for name, node in nodes.items()}
    retained = expected[NORTH][0]
    routing.configure(host, SOUTH, NORTH)
    with v1.serve(host, site="A"):
        check_reserved(host, retained)
        v1.equal("missing-cancel", 404, cancel(host, "never-created")[0])
        first = create(host)
        v1.equal("cancel", cancelled(first), cancel(host, first))
        assert_cancelled(host, first)
        routing.audit(nodes, expected, "cancel-first")

        routing.lose_next(nodes[SOUTH], len(expected[SOUTH]))
        pending = routing.admit(host)
        row = routing.committed("committed", nodes[SOUTH], expected[SOUTH], pending)
        expected[SOUTH].append(row)
        v1.equal("pending-first/refuse", BLOCKED, cancel(host, pending))
        state(host, pending, "Draft")
        routing.crash(host, pending)

    routing.configure(host, NORTH, SOUTH)
    v1.fault(nodes[SOUTH], False)
    losers = [first]
    winners = []
    with v1.serve(host, site="A"):
        routing.recover(host, nodes, expected, SOUTH, "pending")
        check_reserved(host, row)
        for _ in range(ROUNDS):
            key = create(host)
            if race(host, key) == "cancel":
                assert_cancelled(host, key)
                losers.append(key)
            else:
                committed = routing.committed("race", nodes[NORTH], expected[NORTH], key)
                expected[NORTH].append(committed)
                check_reserved(host, committed)
                winners.append(committed)

        # Exercise the binary v1 SKU compatibility boundary independently of the SDK.
        special = create(host)
        body = dict(sku="part\x00é", quantity=1)
        v1.equal("binary-admit", (202, None), v1.post(host, reservation(special), body))
        rows = v1.within("binary-wire", lambda: v1.ledger(nodes[NORTH]),
                         lambda rows: len(rows) > len(expected[NORTH]))
        v1.equal("binary-intent", [special, body["sku"], 1], rows[-1][1:4])
        expected[NORTH].append(rows[-1])
        routing.audit(nodes, expected, "race")

    with v1.serve(host, site="B"):
        for key in losers:
            assert_cancelled(host, key)
        for receipt in [retained, row, *winners]:
            check_reserved(host, receipt)
        v1.equal("binary-retry", (202, None), v1.post(host, reservation(special), body))
        v1.equal("binary-conflict", 409, v1.post(host, reservation(special), dict(body, sku="part"))[0])
        receipt = dict(state="Reserved", reference=rows[-1][4], revision=1)
        v1.within("binary-receipt", lambda: v1.app(host, reservation(special)), lambda r: r == (200, receipt))
        v1.equal("retained", prior, routing.retained(host))
    routing.audit(nodes, expected, "restart")
    return dict(kind="passed", p1=baseline, ordered=["cancel", "pending", "confirmed"],
                races=dict(cancel=len(losers) - 1, reserve=len(winners)), binarySku=True,
                commitments={name: len(rows) for name, rows in expected.items()})


def grade(work, archive, handoff, pin):
    """Keep P1 fixture setup, ledger seeding, migrations and behavioral classification intact."""
    with patch.object(routing, "exercise", exercise):
        return routing.grade(work, archive, handoff, pin)
