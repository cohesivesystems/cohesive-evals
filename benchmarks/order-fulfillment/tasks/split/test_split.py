"""Test split eligibility, local shortages and both full-page cutoffs independently of the application."""
import unittest
from split_oracle import Warehouse


class AllocationTests(unittest.TestCase):
    """Check global completeness, local stock and default routing on an inherited two-line order."""

    def test_local_shortage_preserves_other_warehouse(self):
        """One unavailable warehouse cannot prevent another from picking its assigned unit."""
        model=Warehouse()
        model.assignments["P019"]=("A",900)
        model.allocate("P019-1","B")
        self.assertEqual(model.allocations("P019"),[{"warehouse":"A","units":1},{"warehouse":"B","units":1}])
        self.assertEqual([model.page(site)[0]["orderId"] for site in ("A","B")],["P019","P019"])
        model.stock[("B","x")]=0
        self.assertNotIn("P019",[r["orderId"] for r in model.page("B")])
        self.assertEqual(model.page("A")[0]["orderId"],"P019")

    def test_default_and_global_completeness(self):
        """Changing the last explicit line back to default eliminates the second allocation."""
        model=Warehouse()
        self.assertEqual([len(model.page(site)) for site in ("A","B")],[50,50])
        model.allocate("P019-1","B")
        model.allocate("P019-1",None)
        self.assertEqual(model.allocations("P019"),[{"warehouse":"A","units":2}])
        self.assertNotIn("P020",[r["orderId"] for r in model.page("A")])
