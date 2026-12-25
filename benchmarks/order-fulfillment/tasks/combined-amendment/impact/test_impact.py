"""Verify the frozen C3 cases and independent failure labels without starting the references."""

import unittest

from impact_checks import SCHEDULE, compare, expected, policy, prior


class ImpactTests(unittest.TestCase):
    """Check both timeline branches, policy replacements and exact disclosure boundaries."""

    def test_schedule(self):
        """Each profile has answers for both actors at that position."""
        outcomes = [expected("x", case, name) for case in prior.CASES for name in SCHEDULE[case.current]]
        self.assertEqual(len(outcomes), 19)
        self.assertEqual(sum(row["status"] == "Ready" for row in outcomes), 11)
        self.assertTrue(any(row["reservation"] and not row["recipients"] for row in outcomes))
        self.assertTrue(any(row["status"] == "NoMove" and row["preview"]["ownerChanged"] for row in outcomes))

    def test_ordinal_and_redaction(self):
        """A matching set in the wrong order or a surplus private field must fail."""
        valid = expected("x", prior.CASES[0], "base")
        for field, change in [("recipients", dict(recipients=list(reversed(valid["recipients"])))),
                              ("exact", dict(url=policy("base")["baseUrl"]))]:
            with self.assertRaises(prior.i7.prior.WrongObservation) as caught:
                compare("probe", (200, valid | change), valid)
            self.assertEqual(caught.exception.assertion, "probe/" + field)

    def test_policy_scope(self):
        """Neither preference changes nor the other partner may waive a warehouse restriction."""
        changed = policy("preferred")
        self.assertNotIn("delta", changed["routes"]["central"])
        self.assertEqual(expected("x", prior.CASES[-1], "preferred")["reservation"]["provider"], "harbor")
        self.assertIsNone(expected("x", prior.CASES[0], "split")["reservation"])


if __name__ == "__main__":
    unittest.main()
