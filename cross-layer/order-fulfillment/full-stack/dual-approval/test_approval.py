"""Pin the approval oracle, parent hashes and inherited check inventory independently of SDK code."""
from pathlib import Path
import unittest
from unittest.mock import Mock

from cohesive_evals.evidence import read_json
from dispatch import ARMS
from prepare import parent
from verify_approval import NEW, SCENARIOS, distinct_commit
from verify_membership import SCENARIOS as INHERITED, WrongObservation, evaluate

HERE = Path(__file__).resolve().parent


class ApprovalTests(unittest.TestCase):
    """Distinguish behavioral failures, missing ordering evidence and fixture errors."""

    def test_ledger_controls(self):
        """Detect duplicates, wrong units, changed history and reuse of a prior key or receipt."""
        old = [["other", "another", "stock", 1, "unrelated"], ["a", "order", "stock", 3, "expired"]]
        fresh = ["b", "order", "stock", 3, "new"]
        self.assertEqual(("b", "new"), distinct_commit(old, old + [fresh], "order", "expired"))
        for index, wrong in enumerate(["other", "another", "other-sku", 4, "expired"]):
            with self.subTest(index=index), self.assertRaises(WrongObservation):
                changed = fresh.copy()
                changed[index] = wrong
                distinct_commit(old, old + [changed], "order", "expired")
        for rows in (old, old[::-1] + [fresh], old + [fresh, fresh]):
            with self.subTest(rows=rows), self.assertRaises(WrongObservation):
                distinct_commit(old, rows, "order", "expired")

    def test_inherited(self):
        """Extend all nine checks without replacing or renaming the existing scenario functions."""
        self.assertEqual(9, len(INHERITED))
        self.assertEqual(5, len(NEW))
        self.assertFalse(INHERITED.keys() & NEW.keys())
        for name, scenario in INHERITED.items():
            self.assertIs(scenario, SCENARIOS[name])

    def test_missing_wait_and_setup_do_not_count_as_behavior(self):
        """Only an observed mismatch can establish a separation-of-duties failure."""
        for error, kind in [(WrongObservation("database-lock-approval", "wait", None), "unsupported"),
                            (WrongObservation("approval.removal-wins", 403, 202), "behavioral"),
                            (OSError("fixture unavailable"), "setup")]:
            with self.subTest(kind=kind):
                result = evaluate(Mock(side_effect=error), "proposer_removed", SCENARIOS)
                self.assertEqual(kind, result["kind"])

    def test_parent_hashes(self):
        """Each frozen source must be its own parent, even where the two native fixtures agree."""
        pins = read_json(HERE / "pins/sources.json")
        self.assertEqual(set(ARMS), set(pins))
        for arm in ARMS:
            self.assertEqual(read_json(parent(arm) / "public.json")["submittedTree"], pins[arm]["tree"])
        self.assertEqual(1, len({row["task"] for row in pins.values()}))
        for field in ("database", "payment", "provider", "search"):
            self.assertEqual(pins["cohesive"][field], pins["cohesive-mcp"][field])
