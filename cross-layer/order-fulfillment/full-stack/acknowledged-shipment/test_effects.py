"""Boundedly verify accepted and rejected reference effects and the retained legacy-order example."""
import unittest
from effects import Order


class ShipmentEffects(unittest.TestCase):
    """Check order conservation, grant consumption and the stale-plan control."""

    def test_carried(self):
        """The inherited held order ships one authorized unit; an extra unit is rejected."""
        original = Order(2, True, 1)
        after, result = original.ship(1)
        self.assertEqual(("Shipped", 1, 0), (result, after.remaining, after.released))
        self.assertEqual((after, "Rejected"), after.ship(1))
        self.assertEqual((original, "Rejected"), original.ship(2))

    def test_bounded_quantity(self):
        """Every accepted quantity conserves units; all other inputs preserve the entire order."""
        for remaining in range(1, 9):
            for allowance in range(remaining + 1):
                for quantity in range(-1, 10):
                    original = Order(remaining, True, allowance)
                    after, outcome = original.ship(quantity)
                    if 1 <= quantity <= allowance:
                        self.assertEqual((remaining, allowance, "Shipped"), (after.remaining+quantity, after.released+quantity, outcome))
                    else:
                        self.assertEqual((original, "Rejected"), (after, outcome))
