"""Test the inherited state and both external publication mutations without invoking a candidate."""
import unittest
from cutover_pages import expected


class CutoverPages(unittest.TestCase):
    """Verify effects on both locations and the unaffected historical location."""

    def test_move_and_shortage(self):
        """Moving a high-priority order removes it from A and places it first at B."""
        self.assertEqual(len(expected("H")),50)
        self.assertEqual(expected("B",short=True),[])
        self.assertEqual(expected("B",moved=True)[0],{"orderId":"P016","priority":200})
        self.assertNotIn("P016",[r["orderId"] for r in expected("A",moved=True)])
        self.assertEqual(expected("unknown"),[])
