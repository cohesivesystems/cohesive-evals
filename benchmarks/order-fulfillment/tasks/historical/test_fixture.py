"""Pin the archive size, eligibility mix, independence of stock and final cutoff."""
import json
import unittest
from unittest.mock import Mock, patch
from fixture import COUNT, expected_history, facts, stage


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

    def test_additive_seed_matches_default(self):
        """Both loaders must get the same orders and warehouse facts without reinitializing Node."""
        insert = Mock()
        with patch("fixture.sql") as sql, patch("fixture.command") as command:
            stage("host", "db")
            expected = json.loads(command.call_args_list[0].args[-1])["orders"]
            self.assertIn("--seed", command.call_args.args)
            statements = sql.call_args_list.copy()
            command.reset_mock()
            sql.reset_mock()
            stage("host", "db", insert_orders=insert)
            command.assert_not_called()
            insert.assert_called_once_with("db", expected)
            self.assertEqual(len(expected), COUNT)
            self.assertEqual(statements, sql.call_args_list)
