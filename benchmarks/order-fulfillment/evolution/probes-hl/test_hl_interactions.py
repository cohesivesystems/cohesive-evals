"""Offline regression tests for the H/L decision witnesses and wire assertions."""
import json
from contextlib import nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from qualify import Failure, Probe, fixture, retained_client
from checks import read_cases


class InteractionTests(unittest.TestCase):
    """Check the expected decisions separately from the response comparisons."""

    def setUp(self):
        """Keep the trace private to a single test."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name)

    def decisions(self, aged, review):
        """Collect the oracle's expected completions and pre-request facts without a running host."""
        probe = Probe(Mock(), aged, review, None, self.output)
        decisions = []
        receipt = dict(operationId="test", resultUrl="/fulfillment/results/test")

        def response(method, path, body=None, raw=None):
            """Supply only the admission needed to reach completion prediction."""
            if path == "/fulfillment":
                order, sku = body["orderId"], body["sku"]
                decisions.append((order, probe.states.get(order), order in probe.marked, body["quantity"],
                                  probe.stock.get(sku), probe.limits.get(sku), sku in probe.blocked))
                return 202, receipt
            return 200, None

        def record(code, name, actual, expected):
            """Append the oracle prediction before any successful submission changes the ledger."""
            if code in ("H-03", "L-04") and isinstance(expected, tuple) and "outcome" in expected[1]:
                decisions[-1] += (expected[1]["outcome"],)

        probe.http = response
        probe.replay = Mock()
        probe.check = record
        probe.views = Mock()
        probe.facts = Mock()
        if review:
            probe.markers()
        else:
            probe.hold()
        return decisions

    def test_held_reservation_wins_even_for_matching_input(self):
        """Seed a single held reservation and cover a match and a missing-SKU collision at both ages."""
        for aged in (False, True):
            seed = fixture(aged, False)
            order = "hl-held-reserved"
            self.assertIn(dict(id=order, orderId=order, sku="hl-b", quantity=2), seed["reservations"])
            rows = [d for d in self.decisions(aged, False) if d[0] == order]
            self.assertEqual(rows, [
                (order, "OnHold", False, 2, 10, None, False, "ReservationConflict"),
                (order, "OnHold", False, 0, None, None, False, "ReservationConflict"),
            ])

    def test_isolated_held_limit(self):
        """Exercise both sides of the limit on a held order before releasing it."""
        decisions = self.decisions(True, False)
        self.assertIn(("hl-adirect", "OnHold", False, 3, 10, 2, False, "QuantityLimitExceeded"), decisions)
        self.assertIn(("hl-adirect", "OnHold", False, 2, 10, 2, False, "OrderOnHold"), decisions)

    def test_cancelled_precedence_in_both_marker_worlds(self):
        """Require matching isolated and combined restrictions while each marker is still in effect."""
        decisions = self.decisions(True, True)
        for side, marked in (("hl-a", False), ("hl-b", True)):
            rows = [d[3:] for d in decisions if d[:3] == (side + "cancel", "Cancelled", marked)]
            self.assertEqual(rows, [
                (0, None, None, False, "InventoryMissing"),
                (0, 10, 2, True, "InvalidQuantity"),
                (13, 10, 2, True, "InventoryQuarantined"),
                (2, 10, 2, True, "InventoryQuarantined"),
                (3, 10, 2, False, "QuantityLimitExceeded"),
                (13, 10, 2, False, "QuantityLimitExceeded"),
                (2, 10, 2, False, "OrderCancelled"),
                (13, 10, 20, False, "InsufficientStock"),
                (1, 10, 20, False, "OrderCancelled"),
            ])

    def test_conflict_metadata_is_optional_only_on_conflicts(self):
        """Accept descriptive fields while retaining status, code, replay and success checks."""
        client = Mock()
        probe = Probe(client, False, False, None, self.output)
        probe.views = Mock()
        probe.facts = Mock()
        client.request.return_value = 409, dict(code="OrderOnHold", message="Release first")
        probe.command("hl-saved", "submit", "H-02", "OrderOnHold")
        for response in [(409, None), (409, {}), (409, {"code": 1}), (409, {"code": "OrderNotDraft"}),
                         (400, {"code": "OrderOnHold"})]:
            with self.subTest(response=response), self.assertRaises(Failure):
                client.request.return_value = response
                probe.command("hl-saved", "submit", "H-02", "OrderOnHold")
        client.request.return_value = 200, dict(id="hl-saved", status="Draft", message="extra")
        with self.assertRaises(Failure):
            probe.command("hl-saved", "release-hold", "H-01", "Draft")
        receipt = dict(operationId="1", resultUrl="/fulfillment/results/1")
        result = dict(status="Rejected", outcome="OrderOnHold")
        for code in ("RequestIdentityConflict", "OrderOnHold"):
            client.request.side_effect = [(202, receipt), (200, result), (409, dict(code=code, detail="extra"))]
            if code == "RequestIdentityConflict":
                probe.replay(({}, receipt, result))
            else:
                with self.assertRaises(Failure):
                    probe.replay(({}, receipt, result))

    def test_inherited_conflict_metadata(self):
        """Earlier suites compare the code only on conflicts and retain all other fields."""
        class Client:
            """Provide a controllable HTTP reply without depending on the hidden request helpers."""

            def request(self, *args):
                """Return the raw response chosen by the test."""
                return self.response

        for review in (True, False):
            client = retained_client(Client, review)()
            for status, body, expected in [
                (409, {"code": "CannotSubmit", "message": "held"}, {"code": "CannotSubmit"}),
                (409, {"detail": "held"}, {"detail": "held"}),
                (200, {"code": "unexpected", "text": "x"}, {"code": "unexpected", "text": "x"}),
            ]:
                client.response = status, body
                self.assertEqual(client.request("POST", "/orders/test/submit"), (status, expected))
            client.response = 200, {"status": "Draft", "reviewMarked": 0}
            if review:
                with self.assertRaises(Failure):
                    client.request("GET", "/orders/test")
            else:
                self.assertEqual(client.request("GET", "/orders/test")[1]["reviewMarked"], 0)

    def test_pending_requires_a_witness_before_retry(self):
        """An absent barrier cannot yield a passing or behavioral pending-replay observation."""
        client = Mock()
        receipt = dict(operationId="r", resultUrl="/fulfillment/results/r")
        client.request.return_value = 202, receipt
        probe = Probe(client, False, True, None, self.output)
        blocked = Mock(side_effect=RuntimeError("no waiter"))
        with self.assertRaisesRegex(RuntimeError, "no waiter"):
            probe.pending_replay(nullcontext(blocked))
        self.assertEqual(client.request.call_count, 1)
        blocked.assert_called_once()
        # A completed request observed after a valid barrier cannot satisfy this history either.
        client.request.side_effect = [(202, receipt), (200, {})]
        with self.assertRaisesRegex(Failure, "pending before mark"):
            probe.pending_replay(nullcontext(Mock()))
        self.assertNotIn("hl-retry", probe.marked)

    def test_read_limits(self):
        """Verify seed identities, exact ASCII bytes, row bounds and the two independent read decisions."""
        seed = fixture(True, True)
        cases = list(read_cases(seed))
        self.assertEqual(len(cases), 18)
        self.assertEqual({(c.endpoint, c.marked, c.target) for c in cases},
                         {(endpoint, marked, limit + offset)
                          for endpoint, limit in (("details", 1_000_000), ("availability", 1_000_000), (None, 1000))
                          for marked in (True, False) for offset in (-1, 0, 1)})
        for key in ("orders", "inventory", "reviews", "reservations"):
            ids = [r["sku" if key == "inventory" else "id"] for r in seed[key]]
            self.assertEqual(len(set(ids)), len(ids))
        probe = Probe(Mock(), True, True, None, self.output)
        for case in cases:
            self.assertIn(dict(id=case.order, marked=case.marked), seed["reviews"])
            self.assertIn(dict(sku=case.rows[0]["sku"], available=5), seed["inventory"])
            rows = sorted((r for r in seed["reservations"] if r["orderId"] == case.order), key=lambda r: r["id"])
            replies = []
            for endpoint in ("details", "availability"):
                items = [dict(sku=r["sku"], quantity=r["quantity"], availableStock=5) for r in rows]
                for item, row in zip(items, rows, strict=True):
                    item["id" if endpoint == "details" else "reservationId"] = row["id"]
                value = (dict(id=case.order, reviewMarked=case.marked, status="Submitted", reservations=items)
                         if endpoint == "details" else items)
                data = json.dumps(value, separators=(",", ":")).encode()
                if endpoint == case.endpoint:
                    self.assertEqual(len(data), case.target)
                    self.assertLess(len(rows), 1000)
                if case.endpoint is None:
                    self.assertEqual(len(rows), case.target)
                    self.assertLess(len(data), 1_000_000)
                if len(rows) > 1000 or len(data) > 1_000_000:
                    replies.append((422, b'{"code":"ReadResultTooLarge"}'))
                else:
                    replies.append((200, data))
            probe.client.request_bytes.side_effect = replies
            probe.read_limits([case])
        self.assertEqual(probe.client.request_bytes.call_count, 36)

    def test_bad_boundary_response(self):
        """Reject same-size corruption, wrong rejection shape and misclassified host failures."""
        case = next(read_cases(fixture(False, True)))
        probe = Probe(Mock(), False, True, None, self.output)
        data = json.dumps(case.projection("details"), separators=(",", ":")).encode()
        for payload in (data.replace(b'"quantity":1', b'"quantity":2', 1), data + b" "):
            probe.client.request_bytes.side_effect = [(200, payload)]
            with self.assertRaises(Failure):
                probe.read_limits([case])
        probe.client.request_bytes.side_effect = [(200, data), (422, b'{"code":"ReadResultTooLarge","rows":[]}')]
        with self.assertRaises(Failure):
            probe.read_limits([case])
        probe.client.request_bytes.side_effect = [(500, b"")]
        with self.assertRaises(RuntimeError):
            probe.read_limits([case])
