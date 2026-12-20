"""Keep correction evidence independent of the provider and both candidate implementations."""

import unittest

from correction_checks import A, B, activity, issue, review
from grade import WrongObservation


class CorrectionTests(unittest.TestCase):
    """Check resolution, isolation and activity identity on synthetic receipts."""

    def test_wrong_revision(self):
        """An issue belonging to another revision cannot explain this one."""
        with self.assertRaises(WrongObservation) as failure:
            review("mixed", lambda *_: (200, issue(17, 2)), 2, False)
        self.assertEqual(failure.exception.assertion, "mixed/issue-17")

    def test_reopening_or_resolving_neighbors(self):
        """A late invalid copy cannot reopen a correction or clear unrelated issues."""
        issues = {(B, 17, 3): issue(17, 3, True), (B, 19, 1): issue(19, 1), (B, 18, 2): issue(18, 2)}

        def read(*key):
            """Use a private lookup with no access to the source fixture."""
            return (200, issues[key]) if key in issues else (404, None)

        review("final", read, 3, True)
        for key in list(issues):
            issues[key]["resolved"] = not issues[key]["resolved"]
            with self.assertRaises(WrongObservation):
                review("final", read, 3, True)
            issues[key]["resolved"] = not issues[key]["resolved"]
        issues[A, 17, 3] = issue(17, 3)
        with self.assertRaises(WrongObservation):
            review("final", read, 3, True)

    def test_duplicate_change(self):
        """Equal final stock cannot conceal a reused change identity."""
        rows = [dict(summary=summary, attribution=dict(actor=owner, operation="submit-order",
                                                      source="partner", changeId="duplicate"))
                for owner, summary in ((A, "Available 7 → 5"), (B, "Available 5 → 3"))]
        with self.assertRaises(WrongObservation) as failure:
            activity("stock", rows, [], 2)
        self.assertEqual(failure.exception.assertion, "stock/unique")
