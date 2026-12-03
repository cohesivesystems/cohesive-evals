"""Pin ledger semantics independently of any application or integration SDK."""
import sqlite3
import unittest
from provider import reserve


class ProviderTests(unittest.TestCase):
    """Verify the identity contract used to distinguish a replay from a second financial commitment."""

    def test_exact_replay_conflict_and_new_key(self):
        """Identical payload and key retain one reference; another key creates a second real reservation."""
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE reservations(key TEXT PRIMARY KEY,order_id TEXT,sku TEXT,quantity INTEGER,reference TEXT)")
            status, first = reserve(db, "a", "o", "s", 2)
            self.assertEqual(status, 201)
            self.assertEqual(reserve(db, "a", "o", "s", 2), (200, first))
            self.assertEqual(reserve(db, "a", "o", "s", 3), (409, None))
            status, second = reserve(db, "b", "o", "s", 2)
            self.assertEqual(status, 201)
            self.assertNotEqual(first, second)
            self.assertEqual(db.execute("SELECT count(*) FROM reservations").fetchone(), (2,))
