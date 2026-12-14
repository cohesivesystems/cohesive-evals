"""Independently pin ticket aggregation, release semantics, cutoff and ordinal comparisons."""
import unittest
from page_oracle import Order, page


class PickPageTests(unittest.TestCase):
    """Keep public ordering and eligibility decisions stable across all implementations."""

    def test_ticket(self):
        """A released whole ticket qualifies only when all repeated SKU lines are covered."""
        orders = dict(a=Order("Packed", 2, True, 2))
        args = (orders, {"a": ("L", 1)}, {"a": [("x", 1), ("x", 1)]})
        self.assertEqual(page("L", *args, {("L", "x"): 1}), [])
        self.assertEqual(page("L", *args, {("L", "x"): 2}), [dict(orderId="a", priority=1)])
        orders["a"] = Order("Packed", 2, True, 1)
        self.assertEqual(page("L", *args, {("L", "x"): 2}), [])

    def test_cutoff(self):
        """Compare UTF-16 code units at the boundary between positions fifty and fifty-one."""
        ids = [str(i) for i in range(49)] + ["\ue000", "\U00010000"]
        rows = page("L", {k: Order("Packed",1) for k in ids}, {k: ("L",1) for k in ids},
                    {k: [("x",1)] for k in ids}, {("L","x"):1})
        self.assertEqual(len(rows), 50)
        self.assertEqual(rows[-1]["orderId"], "\U00010000")
