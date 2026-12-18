"""Check recorded stage-one verdicts, projection sources and observed page boundaries."""
import unittest

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import IMAGE
from prepare import SDK
from probe import HERE, ROOT, TARGET


class Evidence(unittest.TestCase):
    """Detect changed inputs, missing cases and accidental weakening of the control."""

    @classmethod
    def setUpClass(cls):
        """Read the checked-in report without a database or a local SDK."""
        cls.report = read_json(HERE / "report.json")
        cls.data = cls.report["conditions"]
        cls.reference, cls.defect = cls.data["cases"]

    def test_inputs(self):
        """Bind the archive revision, harness, grader and application to this record."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.report["postgresImage"], IMAGE)
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["builder"], sha(ROOT.parents[2] / "cohesive_evals/lean_rust.py"))
        for name, digest in self.data["inputs"].items():
            self.assertEqual(sha(ROOT / name), digest, name)
        self.assertEqual(self.reference["model"], sha(HERE / "Search.lean"))
        self.assertEqual(self.reference["program"], self.defect["program"])
        self.assertNotEqual(self.reference["artifact"], self.defect["artifact"])

    def test_verdicts(self):
        """Require the named failure on the mutation and all reference obligations."""
        self.assertEqual(self.reference["condition"], "reference")
        self.assertEqual(self.defect["condition"], "truncated")
        self.assertEqual(self.reference["checks"], {f"MV-0{i}": "passed" for i in range(1, 4)})
        self.assertEqual(self.data["target"], TARGET[1]["id"])
        self.assertEqual(self.defect["checks"][self.data["target"]], "persisted document A")

    def test_pages(self):
        """Reconstruct the stage-one fixture schedule and the overflow checkpoint."""
        expected = [(2, 0), (2, 7), (1, 3), (1, 7), (2, 6), (2, 7), (5, 5), (5, 7), (2, 7)]
        *builds, overflow = self.reference["pages"]
        for (size, count), build in zip(expected, builds, strict=True):
            batches = [min(size, count - start) for start in range(0, count, size)]
            self.assertEqual(build["limits"], [size] * (len(batches) + 1))
            self.assertEqual(build["batches"], batches)
            self.assertEqual(build["stopReads"], len(batches))
        self.assertEqual(overflow, {"overflowCursor": "B9"})
