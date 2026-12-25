"""Exercise the two legal concurrent histories and reject false passes in the archived panel."""

import unittest

from qualify_routing import HERE, read_json, sha, v1
from race.verify_race import BLOCKED, ROUNDS, cancelled, winner


class RaceTests(unittest.TestCase):
    """Require one winner, preservation of P1 and real failures on the earlier applications."""

    def test_legal_outcomes(self):
        """Both serial decisions are allowed even when one wins every concurrent round."""
        self.assertEqual(winner("id", cancelled("id"), (409, None)), "cancel")
        self.assertEqual(winner("id", BLOCKED, (202, None)), "reserve")

    def test_invalid_pairs(self):
        """Reject two successes, two refusals, wrong order identity, malformed responses and host errors."""
        for left, right in ((cancelled("id"), (202, None)), (BLOCKED, (409, None)),
                            (cancelled("other"), (409, None)), (BLOCKED, (202, {})),
                            ((500, None), (202, None)), ((409, None), (202, None))):
            with self.subTest(left=left, right=right), self.assertRaises(v1.WrongObservation):
                winner("id", left, right)

    def test_evidence(self):
        """Cross-check every recorded provider count against the forced decisions and observed races."""
        for arm in ("cohesive", "conventional", "alchemy"):
            with self.subTest(arm=arm):
                folder = HERE / "race"
                report = read_json(folder / (arm + "-results.json"))
                self.assertEqual(arm, report["arm"])
                for name, digest in report["inputs"].items():
                    self.assertEqual(sha(folder / name), digest, name)
                self.assertEqual(report["control"], dict(kind="detected", admissionAfterCancellation=202,
                                                        cancellationWhilePending=200))
                result = report["result"]
                self.assertEqual(result["kind"], "passed")
                self.assertEqual(result["p1"]["kind"], "passed")
                self.assertEqual(result["p1"]["commitments"], {"North": 3, "South": 2})
                self.assertEqual(result["ordered"], ["cancel", "pending", "confirmed"])
                self.assertTrue(result["binarySku"])
                self.assertEqual(sum(result["races"].values()), ROUNDS)
                self.assertEqual(result["commitments"], {"North": 4 + result["races"]["reserve"], "South": 3})
