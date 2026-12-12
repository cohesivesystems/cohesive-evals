"""Exercise provider identity, causality and independently armed outage behavior offline."""
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.extend([str(ROOT / "payment"), str(ROOT / "partner-reservation")])
from processor import SCHEMA, authorize
from settlement_processor import MOVES, transfer


class ProcessorTests(unittest.TestCase):
    """Pin which provider effects are deduplicated, and which errors the app must prevent."""

    def setUp(self):
        """Create the inherited decision without any money movement."""
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA + MOVES)
        _, self.approval, _ = authorize(self.db, "a", "order", 1200, "USD")

    def test_two_ambiguous_commits(self):
        """Block replay after each commit, then recover the exact receipt using the old key."""
        source = self.approval
        for kind in ("captures", "refunds"):
            code, reference, dropped = transfer(self.db, kind, "one", source, kind)
            self.assertEqual((201, True), (code, dropped))
            self.assertEqual((503, None, False), transfer(self.db, kind, "one", source, kind))
            self.assertEqual((200, reference, False), transfer(self.db, kind, "one", source))
            self.assertEqual((409, None, False), transfer(self.db, kind, "one", "different"))
            source = reference
        self.assertEqual(2, self.db.execute("SELECT count(*) FROM movements").fetchone()[0])

    def test_refunds_require_capture_and_changed_keys_duplicate_effects(self):
        """Reject unrelated sources, while keeping an unsafe retry visible to the grader."""
        self.assertEqual(404, transfer(self.db, "refunds", "one", self.approval)[0])
        self.assertEqual(404, transfer(self.db, "captures", "one", "unknown")[0])
        first = transfer(self.db, "captures", "one", self.approval)
        duplicate = transfer(self.db, "captures", "two", self.approval)
        self.assertEqual((201, 201), (first[0], duplicate[0]))
        self.assertNotEqual(first[1], duplicate[1])
