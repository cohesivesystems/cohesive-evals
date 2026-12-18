"""Check recorded both stages' verdicts, projection sources and observed page boundaries."""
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
        cls.reference, cls.defect, cls.enriched, cls.dropped = cls.data["cases"]

    def test_inputs(self):
        """Bind the archive revision, harness, grader and application to this record."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.report["postgresImage"], IMAGE)
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["builder"], sha(ROOT.parents[2] / "cohesive_evals/lean_rust.py"))
        for name, digest in self.data["inputs"].items():
            self.assertEqual(sha(ROOT / name), digest, name)
        self.assertEqual(self.reference["model"], sha(HERE / "Stage1.lean"))
        self.assertEqual(self.enriched["model"], sha(HERE / "Search.lean"))
        self.assertEqual(self.enriched["bridge"], sha(HERE / "Bridge.cs"))
        self.assertNotEqual(self.enriched["bridge"], self.dropped["bridge"])
        for field in ("program", "artifact", "model"):
            self.assertEqual(self.enriched[field], self.dropped[field])
        self.assertEqual(self.reference["program"], self.defect["program"])
        self.assertNotEqual(self.reference["artifact"], self.defect["artifact"])

    def test_verdicts(self):
        """Require the named failure on the mutation and all reference obligations."""
        self.assertEqual(self.reference["condition"], "reference")
        self.assertEqual(self.defect["condition"], "truncated")
        self.assertEqual(self.reference["checks"], {f"MV-0{i}": "passed" for i in range(1, 4)})
        self.assertEqual(self.enriched["condition"], "enriched")
        self.assertEqual(self.dropped["condition"], "dropped")
        self.assertEqual(self.enriched["checks"], {f"MV-0{i}": "passed" for i in range(1, 6)})
        self.assertEqual(self.data["targets"], [TARGET[i]["id"] for i in (1, 2)])
        self.assertEqual(self.defect["checks"][TARGET[1]["id"]], "persisted document A")
        self.assertEqual(self.dropped["checks"][TARGET[2]["id"]], "document Q differs from source projection")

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
        self.assertTrue(all(not build["facilities"] for build in builds))

    def test_directory_batches(self):
        """Reconstruct every distinct Facility request independently of the SDK."""
        pages = self.enriched["pages"]
        self.assertEqual(pages[9], {"overflowCursor": "B9"})
        expected = [(2, 0), (2, 7), (1, 3), (1, 7), (2, 6), (2, 7), (5, 5), (5, 7),
                    (2, 7), (2, 7), (5, 7), (1, 7)]
        # A references shared repeatedly and east once. Q has a dangling key. Z has no Stops.
        owners = [{"shared", "east"}, {"shared"}, {"shared"}, {"shared"}, {"shared"}, {"late"}, set()]
        for (size, count), page in zip(expected, pages[:9] + pages[10:], strict=True):
            batches = [owners[start:min(start + size, count)] for start in range(0, count, size)]
            self.assertEqual(page["limits"], [size] * (len(batches) + 1))
            self.assertEqual(page["batches"], list(map(len, batches)))
            self.assertEqual(page["stopReads"], len(batches))
            keys = [sorted(set.union(*batch)) for batch in batches]
            self.assertEqual(page["facilities"], [group for group in keys if group])
