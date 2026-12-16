"""Pin plan conservation, feasibility and invalid-input behavior across the bounded quantity envelope."""
import unittest
from planning_oracle import expected


class ShipmentSplit(unittest.TestCase):
    """Independent checks for the requested dispatch split."""

    def test_partition(self):
        """The feasible amount is maximal and its complement accounts for every requested unit."""
        for requested in range(1, 33):
            for available in range(33):
                plan = expected("order", requested, available)
                self.assertLessEqual(plan["shipNow"], available)
                self.assertEqual(requested, plan["shipNow"] + plan["supervisorReview"])
                self.assertTrue(plan["shipNow"] == requested or plan["shipNow"] == available)

    def test_invalid(self):
        """Empty orders and nonpositive quantities are rejected before inference."""
        for key, quantity in [("", 1), (" ", 2), ("order", 0), ("order", -1)]:
            with self.assertRaises(ValueError):
                expected(key, quantity, 1)
