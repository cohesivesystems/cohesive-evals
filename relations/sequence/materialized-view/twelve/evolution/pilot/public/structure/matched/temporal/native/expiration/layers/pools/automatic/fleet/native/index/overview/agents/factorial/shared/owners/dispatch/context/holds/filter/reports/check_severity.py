"""Verify the stage 28 inputs and local controls, plus any archived author checkpoints."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_sharing
from severity28 import FAULTS, HERE, IDS, prior, schedule, starter
from severity_results import summary


class SeverityChecks(unittest.TestCase):
    """Reject changed parent sources, omitted controls and inconsistent measurements."""

    def test_inputs(self):
        """Retain all prior inputs except the task and starter."""
        data = read_json(HERE / "manifest.json")
        path = prior.HERE / "manifest.json"
        old = read_json(path)
        self.assertEqual(data, dict(old, previous=sha(path), records=data["records"], sealed=data["sealed"]))
        for key, digest in data["sealed"].items():
            self.assertEqual(sha(HERE / key), digest)
        self.assertEqual(len(data["records"]), 16)
        refs = read_json(HERE / "references.json")
        for slot, row, prev in zip(schedule(), data["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == prev[k] == v for k, v in slot.items()))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            self.assertEqual(row["starter"], row["files"]["work/Search.cs"])
            self.assertEqual(row["files"].keys(), prev["files"].keys())
            self.assertEqual({k for k, v in row["files"].items() if prev["files"][k] != v},
                             {"work/Search.cs", "prompt.md"})
            self.assertEqual(row["images"], prev["images"])
            self.assertEqual(row["positive"], dict(kind="passed", passed=len(IDS), failed=None, reopened=True))
            self.assertEqual(row["control"]["passed"], 115)
            self.assertEqual(row["control"]["failed"], "EV-28-1")
            ref = refs[slot["arm"]]
            self.assertEqual(ref["source"], row["reference"])
            self.assertEqual(ref["scorer"], row["scorer"])
            self.assertTrue(ref["reopened"] and ref["kind"] == "passed")
            self.assertTrue(0 < ref["bytes28"] <= 16 * 1024 * 1024)

    def test_faults(self):
        """Require each targeted mutation to trigger its designated severity check."""
        for fault, row in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            self.assertEqual(fault[:3], (row["name"], row["arm"], row["failed"]))

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Reconcile sources, grades, cache use, direct cumulative diffs and all allocation limits."""
        with (patch.object(check_sharing, "HERE", HERE), patch.object(check_sharing, "IDS", IDS),
              patch.object(check_sharing, "starter", starter), patch.object(check_sharing, "summary", summary),
              patch.object(prior.context, "INDEX", prior.INDEX)):
            check_sharing.SharingChecks.test_results(self)
        for row in read_json(HERE / "measurements.json"):
            self.assertTrue(0 <= row["threeReportBytes"] <= 16 * 1024 * 1024)
            self.assertTrue(0 <= row["twoReportBytes"] <= 16 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
