"""Check that the held-out move affects membership and the cutoff in both independent page calculations."""
import unittest
from verify_moves import OLD,NEW,wanted


class MoveOracleTests(unittest.TestCase):
    """Require a discriminating move in each direction and a complete replacement at the source cutoff."""

    def test_move_and_reverse(self):
        """Both orders stop being complete tickets, and an additional A order enters the page."""
        for site,key in (("A",OLD),("B",NEW)):
            before=[row["orderId"] for row in wanted(site,False)]
            after=[row["orderId"] for row in wanted(site,True)]
            self.assertIn(key,before)
            self.assertNotIn(key,after)
            if site=="A":
                self.assertEqual(len(after),50)
                self.assertEqual(len(set(after)-set(before)),1)
