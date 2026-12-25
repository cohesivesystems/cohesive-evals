"""Pin reason precedence, line aggregation, missing stock and page cutoff independently of the app."""
import unittest
from assessment_oracle import assess
from page_oracle import Order


class AssessmentTests(unittest.TestCase):
    """Use concrete warehouse data whose ranking can be checked by inspection."""

    def test_hold_precedes_shortage_even_when_stock_is_missing(self):
        """All evidence must remain present after an early veto."""
        facts = ({"o": Order("Packed", 2, True)}, {"o": ("A", 10)}, {"o": [("x", 1), ("x", 1)]}, {})
        result = assess("yesterday", "o", facts)
        self.assertEqual(result["reason"], "Held")
        self.assertEqual(result["items"], [dict(sku="x",required=2,available=0)])

    def test_fifty_first_order_is_below_cutoff(self):
        """A complete available ticket can be skipped solely on ranking."""
        ids = [str(i).zfill(2) for i in range(51)]
        facts = ({i:Order("Packed", 1) for i in ids}, {i:("A", 0) for i in ids},
                 {i:[("x", 1)] for i in ids}, {("A","x"):1})
        self.assertEqual(assess("last", "50", facts)["reason"], "BelowCutoff")
        self.assertEqual(assess("edge", "49", facts)["reason"], "Offered")
