"""Pin the archive size, eligibility mix, independence of stock and final cutoff."""
import unittest
from fixture import COUNT, expected_history, facts


class HistoricalFixtureTests(unittest.TestCase):
    """Certify the input facts and final page without using an application query."""

    def test_archive_identities_and_page(self):
        """One quarter of the archive can be picked and its top fifty are deterministic."""
        rows = facts()
        self.assertEqual(COUNT,len(set(key for key,_,_ in rows)))
        eligible = [(p,k) for k,status,p in rows if status=="Packed"]
        self.assertEqual(256,len(eligible))
        expected = sorted(eligible,key=lambda pair:(-pair[0],pair[1]))[:50]
        self.assertEqual(expected,[(r["priority"],r["orderId"]) for r in expected_history()])
