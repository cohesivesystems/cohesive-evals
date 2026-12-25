"""Check the committed upgrade, external-read and replay evidence without Docker."""
import unittest

from cohesive_evals.evidence import read_json, sha
from run import BASE, HERE, SDK, warehouse_search


class Cutover(unittest.TestCase):
    """Require exact inputs and the original behavioral limits."""

    def setUp(self):
        """Load the reference result and common archive metadata."""
        report = read_json(HERE / "report.json")
        self.assertTrue(report["passed"])
        self.data = report["conditions"]
        self.common = read_json(HERE.parents[3] / "lean-rust/report.json")

    def test_revision(self):
        """Tie the predecessor to the same archive used for fulfillment and Relations."""
        parent = self.data["predecessor"]
        self.assertEqual(self.common["sdk"], BASE)
        self.assertEqual(parent["sdk"], BASE)
        self.assertEqual(parent["archive"], self.common["archive"])
        self.assertEqual(parent["terminal"]["imported"], 1024)
        self.assertEqual(self.data["previousStatus"], 404)
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["image"], warehouse_search.IMAGE)
        self.assertEqual(self.data["entry"], sha(HERE / "Cutover.lean"))
        self.assertEqual(self.data["grader"], sha(HERE / "verifier/verify.py.txt"))
        self.assertEqual(self.data["oracle"], sha(HERE.parent / "cutover_pages.py"))

    def test_visibility_and_replay(self):
        """Reject missed deadlines, absent provider reads or an unverified retry."""
        observed = self.data["observations"]
        self.assertEqual(observed["kind"], "passed")
        self.assertGreater(observed["activationReadRounds"], 0)
        self.assertGreaterEqual(observed["externalReadDelta"], 1)
        for metric in ("stockVisibilitySeconds", "movedBothSeconds"):
            self.assertLessEqual(observed[metric], 2)
        replay = self.data["replay"]
        before, written, recovered = replay["versions"]
        self.assertLess(before, written)
        self.assertLess(written, recovered)
        for fact in ("dirtyAfterAbort", "settledAfterRestart", "sameDocument"):
            self.assertTrue(replay[fact])


if __name__ == "__main__":
    unittest.main()
