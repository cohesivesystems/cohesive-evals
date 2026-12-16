"""Check the processor's independent identity, terminal-outcome and acknowledgement rules."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"partner-reservation"))
from processor import SCHEMA, authorize


class ProcessorTests(unittest.TestCase):
    """Pin both kinds of committed decisions and their recovery behavior."""

    def test_approved_and_declined_outcomes_survive_ambiguous_commit(self):
        """Arming the fault drops one committed decision; repeated keys preserve its exact original outcome."""
        for amount,first,replayed in ((50000,201,200),(50001,422,422)):
            with self.subTest(amount=amount),sqlite3.connect(":memory:") as db:
                db.executescript(SCHEMA)
                status,ref,drop=authorize(db,"key","order",amount,"USD",armed=True)
                self.assertEqual((status,drop),(first,True))
                self.assertEqual(authorize(db,"key","order",amount,"USD",armed=True),(503,None,False))
                self.assertEqual(authorize(db,"key","order",amount,"USD"),(replayed,ref,False))
                self.assertEqual(authorize(db,"key","order",amount+1,"USD"),(409,None,False))
                self.assertEqual(db.execute("SELECT count(*) FROM authorizations").fetchone(),(1,))
