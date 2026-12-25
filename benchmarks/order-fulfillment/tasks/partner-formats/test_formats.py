"""Pin protocol, progress and identity assertions without reading either reference."""

from pathlib import Path
import sys
import tempfile
import unittest

from format_checks import check_source, stock_activity
from grade import WrongObservation

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-reservation"))
from cartons import respond


class FormatTests(unittest.TestCase):
    """Verify the two independent test surfaces on positive and negative examples."""

    def test_body(self):
        """Require explicit null on first POST and preserve opaque cursors on idle pages."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for bad in ({}, {"cursor": None}, {"after": "live+/=2"}, {"after": None, "extra": 1}):
                with self.assertRaises(ValueError):
                    respond("/changes", bad, root)
            (root / "cartons-0").touch()
            page, _ = respond("/changes", {"after": None}, root)
            self.assertEqual(page["continuation"], "ct+/&=漢")
            idle, _ = respond("/changes", {"after": page["continuation"]}, root)
            self.assertEqual(idle, {"changes": [], "continuation": "ct+/&=漢"})

    def test_resume(self):
        """A correct final token cannot mask a reset, foreign stream or missing page."""
        rows = [["cartons", 1, "page"], ["cartons", 2, "idle"]]
        check_source("post", rows, "cartons", 1, 1)
        for bad in ([["cartons", 0, "idle"], *rows], [*rows, ["live", 2, "idle"]], rows[1:]):
            with self.assertRaises(WrongObservation):
                check_source("post", bad, "cartons", 1, 1)

    def test_spoof(self):
        """A correct stock balance from the wrong partner still fails the audit check."""
        row = dict(summary="Available 7 → 5", attribution=dict(
            actor="partner-b", source="partner", operation="submit-order", changeId="one"))
        with self.assertRaises(WrongObservation) as error:
            stock_activity("stock", [row], [], 1)
        self.assertEqual(error.exception.assertion, "stock/actor")
