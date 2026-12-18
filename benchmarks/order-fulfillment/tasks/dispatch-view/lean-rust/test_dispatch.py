"""Check the retained dispatch evidence against the archived parent and current grader."""

import unittest

from build_dispatch import HERE, PREVIOUS, SDK
from cohesive_evals.evidence import read_json, sha


class DispatchEvidence(unittest.TestCase):
    """Detect drift in the application, grader, checkpoint and observed repair schedule."""

    def test_provenance(self):
        """Bind the retained result to the actual source and pre-cancellation dump."""
        report = read_json(HERE / "report.json")
        self.assertTrue(report["passed"])
        result = report["conditions"]
        self.assertEqual(result["sdk"], SDK)
        self.assertEqual(result["grader"], sha(HERE.parent / "verify_view.py"))
        self.assertEqual(result["runner"], sha(HERE / "run.py"))
        self.assertEqual(result["source"], sha(HERE / "Dispatch.lean"))
        self.assertEqual(result["checkpoint"], sha(PREVIOUS / "evidence/database.dump"))
        self.assertNotEqual(result["artifact"], result["parent"])

    def test_qualification(self):
        """Preserve the negative control, original ledger and all shared schedule outcomes."""
        result = read_json(HERE / "report.json")["conditions"]
        self.assertEqual(result["parentStatus"], 404)
        self.assertTrue(result["ledgerPreserved"])
        self.assertEqual(result["observations"], dict(
            kind="passed", seed=129, committedWriterChanges=24, resyncs=2,
            unrelatedTupleRetained=True, storageKind="r"))


if __name__ == "__main__":
    unittest.main()
