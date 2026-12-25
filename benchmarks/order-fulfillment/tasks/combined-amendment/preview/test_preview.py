"""Verify the counterfactual schedule and selective failure labels without a candidate runtime."""

import unittest

from preview_checks import CASES, compare, expected, i7
from qualify_c2 import check_silence


class PreviewTests(unittest.TestCase):
    """Check all four outcomes, independent fields and the observation boundary."""

    def test_cases(self):
        """Same destination can still mean a different accountable operator."""
        answers = [expected("x", case) for case in CASES]
        self.assertEqual([(p["warehouseChanged"], p["ownerChanged"]) for p in answers],
                         [(True, False), (True, True), (False, False), (False, True), (True, True)])
        self.assertEqual(answers[0]["decision"], answers[3]["decision"])
        self.assertNotEqual(answers[3]["decision"], answers[4]["decision"])

    def test_wrong_source(self):
        """A past assignment cannot substitute for current state."""
        case = CASES[0]
        faulty = expected("x", case)
        faulty["before"]["warehouse"] = "central"
        with self.assertRaises(i7.prior.WrongObservation) as caught:
            compare(case, "x", (200, faulty))
        self.assertEqual(caught.exception.assertion, case.label + "/before")

    def test_side_effects(self):
        """Changed physical evidence and additional source calls must fail independently."""
        for after, traffic, label in [({"orders": "b"}, [0, 0], "writes"), ({"orders": "a"}, [0, 1], "calls")]:
            with self.assertRaises(i7.prior.WrongObservation) as caught:
                check_silence({"orders": "a"}, after, traffic)
            self.assertEqual(caught.exception.assertion, "preview/" + label)


if __name__ == "__main__":
    unittest.main()
