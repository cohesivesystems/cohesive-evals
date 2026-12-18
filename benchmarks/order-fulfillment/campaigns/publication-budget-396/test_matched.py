"""Verify scheduling, token policy and test selection without author or database access."""
from pathlib import Path
import tempfile
import unittest

from matched import ARMS, BUDGET, schedule
from replay_telemetry import changed_tests


class MatchedTests(unittest.TestCase):
    """Keep both Cohesive arms distinct and prevent unrelated tests from earning credit."""

    def test_schedule(self):
        """Every block contains four conditions for one repetition with unique submission ids."""
        items = list(schedule())
        self.assertEqual(items, list(schedule()))
        self.assertEqual(len({item["id"] for item in items}), 20)
        for start in range(0, 20, 4):
            block = items[start:start + 4]
            self.assertEqual({item["condition"] for item in block}, set(ARMS))
            self.assertEqual(len({item["repeat"] for item in block}), 1)
        self.assertIn("40,000", BUDGET.prompt("Task"))

    def test_source_selection(self):
        """An unchanged inherited suite does not count as a submitted telemetry test."""
        with tempfile.TemporaryDirectory() as temp:
            parent, work = Path(temp) / "before", Path(temp) / "after"
            for folder in (parent, work):
                (folder / "tests").mkdir(parents=True)
                (folder / "tests/old.test.js").write_text("same")
            (work / "tests/new.test.js").write_text("new")
            self.assertEqual(list(changed_tests(work, parent)), ["tests/new.test.js"])
