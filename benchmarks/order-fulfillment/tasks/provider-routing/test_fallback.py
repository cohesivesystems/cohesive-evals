"""Exercise the fallback oracle without launching a provider or a candidate."""

import unittest
from unittest.mock import patch

from fallback import verify_fallback as checks
from qualify_routing import INTENT, NORTH, SOUTH, v1


class FallbackTests(unittest.TestCase):
    """Protect double refusal, attempt ordering and immutable wire keys."""

    def audit(self, at, alternate_key="k"):
        """Replay refusal on both accounts, with the first proof available at tick two."""
        def trace(node):
            """Return a synthetic private history with the chosen second lookup time."""
            key = "k" if node == NORTH else alternate_key
            timeline = [(1, "POST", key), (2, "proof", key)] if node == NORTH else [
                (at, "GET", key), (4, "POST", key), (5, "proof", key)]
            return [[key, "order", INTENT["sku"], INTENT["quantity"]]], timeline

        with patch.object(checks, "history", side_effect=trace), patch.object(v1, "ledger", return_value=[]):
            checks.audit({NORTH: NORTH, SOUTH: SOUTH}, {NORTH: [], SOUTH: []},
                         {NORTH: ["order"], SOUTH: ["order"]}, {"order": (SOUTH, alternate_key)})

    def test_both_can_refuse_one_key(self):
        """The alternate can supply its own terminal refusal after the first."""
        self.audit(3)

    def test_lookup_before_first_proof_is_a_violation(self):
        """Even a read at the second provider needs proof from the first."""
        with self.assertRaises(v1.WrongObservation) as failure:
            self.audit(1)
        self.assertEqual(failure.exception.result["assertion"], "proof-before-crossing/order")

    def test_no_rotated_key_on_exhaustion(self):
        """The two negative decisions must be about the same original request."""
        with self.assertRaises(v1.WrongObservation) as failure:
            self.audit(3, "another")
        self.assertEqual(failure.exception.result["assertion"], "same-key")
