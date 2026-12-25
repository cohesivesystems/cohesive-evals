"""Pin hand-calculated daylight-saving, boundary and duplicate outcomes independently of the applications."""
import unittest
from report_oracle import INITIAL, LATE, ORDERS, ZONES, report


class DailyTests(unittest.TestCase):
    """Capture the local-day boundary and promised-deadline behavior at the fall transition."""

    def test_previous_and_next_local_midnight(self):
        """Both occurrences of 01:30 are due on the same day; next midnight's shipment changes only the next backlog."""
        before=report("A","2026-11-01",ZONES,ORDERS,INITIAL)
        self.assertEqual((before["dueOrders"],before["onTimeOrders"],before["heldUnits"]),(2,0,7))
        after=report("A","2026-11-01",ZONES,ORDERS,INITIAL+[LATE,LATE])
        self.assertEqual((after["onTimeBasisPoints"],after["heldUnits"]),(5000,5))
        self.assertEqual(report("A","2026-11-02",ZONES,ORDERS,INITIAL+[LATE])["heldUnits"],3)
        self.assertIsNone(report("B","2026-11-01",ZONES,ORDERS,INITIAL)["onTimeBasisPoints"])
