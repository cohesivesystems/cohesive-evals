"""Pin independent discovery examples and exhaust the bounded allowance arithmetic."""
import unittest

from dispatch_oracle import offer


class DispatchOffers(unittest.TestCase):
    """Check terminal, repeated and quantity-bearing commands against the frozen public contract."""

    def test_terminal_and_repeat(self):
        """Completed shipment has no successor while cancelled orders still accept repeat cancellation."""
        self.assertEqual(offer("s", "Shipped", False, 0, 0)["actions"], [])
        self.assertEqual(offer("c", "Cancelled", False, 2, 0)["actions"], [{"name": "cancel"}])

    def test_quantity_bounds_partition_remaining(self):
        """Every held unit is either eligible for shipping or for release, including zero endpoints."""
        for remaining in range(10):
            for released in range(remaining + 1):
                actions = offer("x", "Packed", True, remaining, released)["actions"]
                self.assertEqual([a["name"] for a in actions], sorted(a["name"] for a in actions))
                bounds = {a["name"]: (a["minQuantity"], a["maxQuantity"]) for a in actions if "minQuantity" in a}
                expected = {k: (1, n) for k, n in [("ship", released), ("release-quantity", remaining-released)] if n}
                self.assertEqual(bounds, expected)
