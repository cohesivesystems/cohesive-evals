"""Check I8 expectations against hand-counted observations before either application is graded."""

import unittest

from coverage_oracle import FIRST, SECOND, START, expected

NOW = START + 900


class CoverageOracleTests(unittest.TestCase):
    """Pin report fields at the opening, correction and idle cuts."""

    def test_inherited_holes(self):
        """The later accepted order counts even though it follows a gap."""
        self.assertEqual(expected(SECOND, 5, NOW), dict(
            partner="partner-b", announced=8, processed=6, covered=4, through=3, lagSeconds=840,
            unresolved=[
                dict(externalId="ext-19", revision=1, reason="InvalidPack", ageSeconds=840),
                dict(externalId="ext-18", revision=2, reason="InvalidPack", ageSeconds=720),
            ]))

    def test_independent_paused_source(self):
        """A pending change with the same key as a covered carton change is still late."""
        self.assertEqual(expected(FIRST, 1, NOW), dict(
            partner="partner-a", announced=2, processed=1, covered=1, through=1,
            unresolved=[], lagSeconds=780))
        self.assertEqual(expected(FIRST, 1, NOW + 37)["lagSeconds"], 817)
        self.assertEqual(expected(FIRST, 2, NOW + 37)["lagSeconds"], 0)

    def test_reverse_corrections(self):
        """Resolving a later failure increases the total without moving the contiguous prefix."""
        for pages, covered, through, lag in [(7, 6, 3, 840), (8, 7, 3, 840), (9, 8, 8, 0)]:
            with self.subTest(pages=pages):
                row = expected(SECOND, pages, NOW)
                self.assertEqual((row["processed"], row["covered"], row["through"], row["lagSeconds"]),
                                 (8, covered, through, lag))
        self.assertEqual(expected(SECOND, 9, NOW), expected(SECOND, 10, NOW))

    def test_clock_and_resend(self):
        """A retry cannot reset age or reopen the repaired record."""
        self.assertEqual(expected(SECOND, 4, NOW), expected(SECOND, 5, NOW))
        after = expected(SECOND, 5, NOW + 37)
        self.assertEqual(after["lagSeconds"], 877)
        self.assertEqual([row["ageSeconds"] for row in after["unresolved"]], [877, 757])

    def test_empty_and_invalid_cuts(self):
        """No work is distinct from a nonexistent barrier or an unready source manifest."""
        row = expected(SECOND, 0, NOW)
        self.assertEqual([row[k] for k in ("processed", "covered", "through", "lagSeconds")], [0, 0, 0, 900])
        self.assertEqual(row["unresolved"], [])
        with self.assertRaises(ValueError):
            expected(FIRST, 3, NOW)
        with self.assertRaises(ValueError):
            expected(SECOND, 7, START)
