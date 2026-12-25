"""Enumerate every reachable serial ledger state and check conservation under arbitrary repeats and restarts."""
import unittest
from oracle import Ledger, apply, serial_outcomes


class CancellationOracle(unittest.TestCase):
    """Test the evaluator ledger separately from the submitted implementation."""

    def test_racing_responses_and_stock(self):
        """Both possible linearizations have a distinct authorized shipment and stock credit."""
        self.assertEqual({(409, 200, Ledger(1, 2, 0, 0, 9)), (200, 200, Ledger(2, 1, 0, 0, 8))},
                         serial_outcomes())

    def test_all_reachable_states(self):
        """At the fixed point every edge conserves units, credits only cancelled stock and survives restart."""
        seen = {Ledger()}
        pending = [Ledger()]
        edges = 0
        while pending:
            before = pending.pop()
            for op in ("ship", "cancel", "restart"):
                status, after = apply(before, op)
                edges += 1
                self.assertEqual(3, after.shipped + after.cancelled + after.outstanding)
                self.assertEqual(7 + after.cancelled, after.available)
                self.assertTrue(0 <= after.allowance <= after.outstanding)
                if op == "restart" or status == 409 or before.cancelled:
                    self.assertEqual(before, after)
                if after not in seen:
                    seen.add(after)
                    pending.append(after)
        self.assertEqual((4, 12), (len(seen), edges))
