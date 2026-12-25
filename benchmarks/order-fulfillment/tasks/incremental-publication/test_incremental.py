"""Pin the sparse writer cases, complete-page expectations and PostgreSQL accounting."""
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from grade_incremental import WrongObservation
from incremental import BUDGET, SITES, WIDTH, check_documents, corrections, difference, ranked


class IncrementalPublicationTests(unittest.TestCase):
    """Exercise the benchmark independently of a Docker installation or participant."""

    def test_budget_excludes_a_single_full_sweep(self):
        """Keep the allowance below a full source scan and above seven selective reads."""
        self.assertLess(BUDGET, SITES * WIDTH)
        self.assertGreater(BUDGET, WIDTH * 7)

    def test_each_edit_changes_a_visible_page(self):
        """A last-good cache must fail at every step, including the rollback of a correction."""
        pages = {}
        steps = corrections()
        self.assertEqual(len(steps), 6)
        self.assertEqual(sum(len(change) for _, _, change in steps), 7)
        for label, _, change in steps:
            for key, rows in change.items():
                self.assertNotEqual(rows, pages.get(key, ranked(key)), label)
                pages[key] = rows

    def test_indirect_and_moved_rows(self):
        """The boundary replacement and both sides of a move have independently fixed identities."""
        changes = {label: pages for label, _, pages in corrections()}
        self.assertEqual(changes["stock-out"]["W88"], [])
        self.assertEqual(changes["short"]["W37"][-1], dict(orderId="W37-205", priority=205))
        self.assertEqual(changes["repair"]["W37"][-1], dict(orderId="W37-206", priority=206))
        self.assertEqual(changes["move"]["W37"][0], dict(orderId="W37-254", priority=254))
        self.assertEqual(changes["move"]["W192"][0], dict(orderId="W37-255", priority=256))
        self.assertEqual(changes["promote"]["W211"][0], dict(orderId="W211-1", priority=300))

    def test_count_new_auxiliary_indexes_too(self):
        """New relations count from zero, and previous work is excluded."""
        before = dict(epoch=None, enabled="on", reads={"1": ["stock", 80, 15]})
        after = dict(epoch=None, enabled="on", reads={"1": ["stock", 82, 17], "2": ["queue", 0, 9]})
        self.assertEqual(difference(before, after), {
            "stock": dict(sequential=2, index=2), "queue": dict(sequential=0, index=9)})

    def test_counter_loss_is_invalid(self):
        """Missing, disabled or decreasing counters cannot masquerade as an efficient implementation."""
        before = dict(epoch=None, enabled="on", reads={"1": ["line", 10, 10]})
        for delta in (dict(epoch="changed"), dict(enabled="off"), dict(reads={}),
                      dict(reads={"1": ["line", 9, 20]}), dict(reads={"1": ["line", 20, 9]})):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                difference(before, dict(before, **delta))

    def test_missing_index_after_activation(self):
        """An unavailable publication after Active is a behavioral failure."""
        response = CompletedProcess([], 22, stdout="", stderr="HTTP 404")
        with patch("incremental.command", return_value=response), self.assertRaises(WrongObservation) as failure:
            check_documents("host", {"W0": []})
        self.assertEqual(failure.exception.result["assertion"], "document-batch")
