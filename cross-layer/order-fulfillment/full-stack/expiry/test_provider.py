"""Check the partner's atomic replacement, conflicting replay and terminal no-stock semantics."""
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "partner-reservation"))
from provider_expiry import SCHEMA, replace


class ReplacementTests(unittest.TestCase):
    """Use an independent in-memory partner ledger with two confirmed reservations."""

    def test_replay_conflict_and_terminal_decision(self):
        """Each expired reference can obtain at most one new external identity."""
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO reservations VALUES(?,?,?,?,?)",
                           [(ref, "order", "sku", 3, ref) for ref in ("a","b")])
            db.executemany("INSERT INTO expiries VALUES(?,?)", [("a",1),("b",0)])
            db.commit()
            status, receipt = replace(db, "first", "a")
            self.assertEqual(status, 201)
            self.assertEqual(replace(db, "first", "a"), (200, receipt))
            self.assertEqual(replace(db, "another-key", "a"), (409, None))
            self.assertEqual(replace(db, "first", "b"), (409, None))
            for _ in range(2):
                self.assertEqual(replace(db, "second", "b"), (422, None))
            self.assertEqual(db.execute("SELECT count(*) FROM reservations").fetchone(), (3,))
