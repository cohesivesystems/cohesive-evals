"""Check the public worked example and safety properties of every reachable bounded model state."""
import unittest

from release_oracle import Order, explore, step


class ReleaseContract(unittest.TestCase):
    """Exercise conservation, allowance, restart-compatible state and rejection atomicity."""

    def test_worked_example(self):
        """The held-order grant authorizes exactly two units and rejects overshipping afterward."""
        order = Order()
        for name, qty, status, remaining, allowance in [
            ("release-quantity", 2, 200, 3, 2), ("ship", 1, 200, 2, 1), ("ship", 2, 409, 2, 1),
            ("unpack", None, 200, 2, 1), ("pack", None, 200, 2, 1), ("hold", None, 200, 2, 0),
        ]:
            actual, order = step(order, name, qty)
            self.assertEqual((actual, order.remaining, order.released), (status, remaining, allowance))

    def test_reachable_transitions(self):
        """Every bounded trace conserves stock and every failed operation preserves the entire order."""
        for _, old, name, qty, status, new in explore():
            with self.subTest(old=old, command=name, quantity=qty):
                self.assertTrue(0 <= new.released <= new.remaining <= 3)
                self.assertEqual(new.status == "Shipped", new.remaining == 0)
                if not new.held:
                    self.assertEqual(0, new.released)
                if status != 200:
                    self.assertEqual(old, new)
                elif name == "ship":
                    self.assertEqual(old.remaining - qty, new.remaining)
                    if old.held:
                        self.assertEqual(old.released - qty, new.released)
                else:
                    self.assertEqual(old.remaining, new.remaining)
