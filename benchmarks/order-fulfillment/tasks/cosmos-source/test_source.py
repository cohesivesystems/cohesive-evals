"""Pin the independent historical page oracle used after cross-partition delivery."""
import unittest

from verify_source import history_page


class HistoricalPage(unittest.TestCase):
    """Check threshold, refill and identity preservation of the independently computed historical page."""

    def test_quantity_removes_only_the_exhausted_line(self):
        """Raising the leading line above stock promotes the next eligible order into a full page."""
        prior = history_page()
        current = history_page(prior[0]["orderId"])
        self.assertEqual(50, len(prior))
        self.assertEqual(50, len(current))
        self.assertEqual(prior[1:], current[:-1])
        self.assertNotIn(current[-1]["orderId"], {row["orderId"] for row in prior})

    def test_unknown_line_has_no_effect(self):
        """An unrelated identity leaves every ranked row and its serialized fields unchanged."""
        self.assertEqual(history_page(), history_page("absent"))
