"""Check the independent C1 schedule against manually enumerated public observations."""

import unittest
from unittest.mock import patch

import c1_checks as checks


class ContractTests(unittest.TestCase):
    """Exercise distinct dispatch positions and prove bad evidence produces named failures."""

    def test_duplicate(self):
        """Two duplicate revisions appear on the third new page and add no positions."""
        pages = checks.dispatch()["partner-b"][10:]
        self.assertEqual([[r["revision"] for r in p["changes"]] for p in pages],
                         [[6], [7], [7, 6], [8], [9]])
        self.assertEqual(len(set(p["after"] for p in pages)), 5)

    def test_processed_is_not_attempts(self):
        """A candidate counting duplicate revisions as new coverage fails the public check."""
        report = dict(partner="partner-b", announced=12, processed=12, covered=12,
                      through=12, unresolved=[], lagSeconds=0)
        first = checks.i8.oracle.expected("partner-a", 2, checks.CLOCK)
        with patch.object(checks, "request", side_effect=[(200, first), (200, report)]):
            with self.assertRaises(checks.i7.prior.WrongObservation) as caught:
                checks.coverage("host", {checks.OP: "token"}, 3)
        self.assertEqual(caught.exception.result["assertion"], "coverage/3/partner-b")


if __name__ == "__main__":
    unittest.main()
