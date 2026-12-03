"""Pin the dispatch quantity rule separately from candidate or database execution."""
import unittest
from verify_view import quantity


class QuantityTests(unittest.TestCase):
    """Check all status and hold branches on independently known examples."""

    def test_packed_held_and_unheld(self):
        """A partial release authorizes only its allowance while an unheld order exposes its balance."""
        self.assertEqual(quantity("Packed",True,3,1),1)
        self.assertEqual(quantity("Packed",False,3,0),3)

    def test_nonpacked_and_empty(self):
        """No work can ship in these states even when a stale positive allowance is present."""
        for status in ("Draft","Submitted","Cancelled","Shipped"):
            self.assertEqual(quantity(status,True,3,1),0)
        self.assertEqual(quantity("Packed",False,0,0),0)
