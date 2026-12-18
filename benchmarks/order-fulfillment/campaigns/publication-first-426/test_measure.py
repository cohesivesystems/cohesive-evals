"""Check #426 measurement and censoring without Docker or archived user content."""
import unittest

import measure
from restore import counters


def usage(total, delta):
    """Create consistent usage observations with half of the input cached."""
    def counts(n):
        """Return counters for n input tokens."""
        return dict(inputTokens=n, cachedInputTokens=n // 2, outputTokens=0, totalTokens=n)

    return dict(method="thread/tokenUsage/updated",
                params=dict(tokenUsage=dict(total=counts(total), last=counts(delta))))


def command(status, ms, scans):
    """Represent a completed test command, including a scan report."""
    item = dict(type="commandExecution", command="dotnet run --project tests/Example",
                exitCode=status, completedAtMs=ms, aggregatedOutput=f"Scan entries: {scans}")
    return dict(method="item/completed", params=dict(item=item))


class MeasurementTests(unittest.TestCase):
    """Exercise observed milestones independently of the final replay result."""

    def setUp(self):
        """Start with a failed run and two successful executions at different scan costs."""
        origin = dict(method="item/completed", params=dict(item=dict(type="userMessage", startedAtMs=1000)))
        self.events = [origin, usage(200, 200), command(1, 1500, 100), usage(240, 40),
                       command(0, 2250, 50000), usage(300, 60), command(0, 3500, 48000), usage(340, 40)]

    def test_first_pass_and_later_budget(self):
        """Measure the earliest process success separately from the first in-budget observation."""
        row = measure.milestone(self.events, [2, 4, 6], measure.defaults.BUDGET)
        self.assertEqual((row["preceding"], row["following"], row["seconds"]), (120, 150, 1.25))
        self.assertEqual(row["withinSeconds"], 2.5)

    def test_censored(self):
        """Keep no-run and unsuccessful trials visible without assigning a synthetic time."""
        for runs, status in (([], "no-run"), ([2], "no-success")):
            row = measure.milestone(self.events, runs, measure.defaults.BUDGET)
            self.assertEqual(row["status"], status)
            self.assertNotIn("seconds", row)

    def test_no_build_or_missing_usage(self):
        """Refuse missing usage and builds that were misclassified as test runs."""
        with self.assertRaises(ValueError):
            measure.milestone(self.events[:-1], [6], measure.defaults.BUDGET)
        self.events[4]["params"]["item"]["command"] = "dotnet build tests/Example"
        with self.assertRaises(ValueError):
            measure.milestone(self.events, [4], measure.defaults.BUDGET)

    def test_stock_counters(self):
        """Reject ambiguous or inconsistent scan reports."""
        sample = "Table = picking_stock, Sequential = 11, Index = 2, Total = 13"
        self.assertEqual(counters(sample)["total"], 13)
        for invalid in ("", sample * 2, sample.replace("13", "14")):
            with self.assertRaises(ValueError):
                counters(invalid)


if __name__ == "__main__":
    unittest.main()
