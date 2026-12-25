"""Check the retained dispatch evidence against the archived parent and current grader."""

import unittest

from build_dispatch import HERE, MODES, PREVIOUS, SDK
from cohesive_evals.evidence import read_json, sha


class DispatchEvidence(unittest.TestCase):
    """Detect drift in the application, grader, checkpoint and observed repair schedule."""

    def test_paired_qualification(self):
        """Use identical source, parent, binary, database image and grading schedule."""
        control = read_json(HERE / "report.json")
        bounded = read_json(HERE / "bounded.json")
        self.assertEqual(control["postgresImageId"], bounded["postgresImageId"])
        for field in ("host", "archive", "parent", "source"):
            self.assertEqual(control["conditions"][field], bounded["conditions"][field])
        self.assertNotEqual(control["conditions"]["artifact"], bounded["conditions"]["artifact"])
        for mode, report in (("Transactional", control), ("Bounded", bounded)):
            with self.subTest(mode=mode):
                self.assertTrue(report["passed"])
                result = report["conditions"]
                self.assertEqual(result["entry"], sha(HERE / f"{mode}.lean"))
                self.assertEqual(result["maintenance"], MODES[mode])
                self.check_result(result)

    def check_result(self, result):
        """Bind the result to the shared grader, source and pre-cancellation dump."""
        self.assertEqual(result["sdk"], SDK)
        self.assertEqual(result["grader"], sha(HERE.parent / "verify_view.py"))
        self.assertEqual(result["runner"], sha(HERE / "run.py"))
        self.assertEqual(result["source"], sha(HERE / "Dispatch.lean"))
        self.assertEqual(result["checkpoint"], sha(PREVIOUS / "evidence/database.dump"))
        self.assertNotEqual(result["artifact"], result["parent"])

        self.assertEqual(result["parentStatus"], 404)
        self.assertTrue(result["ledgerPreserved"])
        self.assertEqual(result["observations"], dict(
            kind="passed", seed=129, committedWriterChanges=24, resyncs=2,
            unrelatedTupleRetained=True, storageKind="r"))


if __name__ == "__main__":
    unittest.main()
