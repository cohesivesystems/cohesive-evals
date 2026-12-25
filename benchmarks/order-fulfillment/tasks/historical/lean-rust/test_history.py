"""Check the historical run against the pinned SDK, prior checkpoint and independent oracle."""
import math
from pathlib import Path
import sys
import unittest

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
RANKED = HERE.parents[1] / "ranked/lean-rust"
sys.path.insert(0, str(HERE.parent))
import fixture


class HistoryEvidence(unittest.TestCase):
    """Reject missing observations and evidence carried from a different build."""

    @classmethod
    def setUpClass(cls):
        """Load the checked-in observations once for the suite."""
        cls.report = read_json(HERE / "report.json")
        cls.data = cls.report["conditions"]

    def test_provenance(self):
        """The import and the prior task share a host, archive, database image and exact parent."""
        ranked = read_json(RANKED / "report.json")
        self.assertIs(self.report["passed"], True)
        self.assertIs(ranked["passed"], True)
        self.assertEqual(self.report["postgresImageId"], ranked["postgresImageId"])
        for key in ("sdk", "host", "archive"):
            self.assertEqual(self.data[key], ranked["conditions"][key])
        self.assertEqual(self.data["parent"], ranked["conditions"]["artifact"])
        self.assertNotEqual(self.data["artifact"], self.data["parent"])
        self.assertEqual(self.data["source"], sha(HERE / "History.lean"))
        self.assertEqual(self.data["runner"], sha(HERE / "run.py"))
        self.assertEqual(self.data["previousStatus"], 404)
        self.assertEqual(self.data["graders"], {
            name: sha(HERE.parent / name) for name in ("verify.py", "commit_fault.py", "fixture.py")})

    def test_controls_and_pages(self):
        """Match both windows, the cold page and the final control contract."""
        run = self.data["operating"]
        self.assertEqual(run["kind"], "passed")
        self.assertEqual([w["rate"] for w in run["windows"]], [16, 4])
        for window in run["windows"]:
            self.assertGreater(window["reads"], 0)
            self.assertGreaterEqual(window["elapsedSeconds"], 6)
            self.assertGreaterEqual(window["completed"], 3 * window["rate"])
            self.assertLessEqual(window["completed"], math.ceil(window["elapsedSeconds"] * window["rate"]) + 2)
        self.assertGreaterEqual(run["pausedAt"], sum(w["completed"] for w in run["windows"]))
        self.assertLess(run["pausedAt"], fixture.COUNT)
        self.assertEqual(len(run["liveVisibilitySeconds"]), 2)
        self.assertLessEqual(max(run["liveVisibilitySeconds"]), 2)
        self.assertLessEqual(run["catchupSeconds"], 60)
        self.assertEqual(run["historyPage"], fixture.expected_history())
        self.assertEqual(run["imported"], fixture.COUNT)
        self.assertEqual(self.data["terminal"], dict(batchId=fixture.BATCH, state="Completed",
                                                    rowsPerSecond=128, total=fixture.COUNT, imported=fixture.COUNT))

    def test_commit_abort(self):
        """Compare independent ticket counts before and after replay."""
        fault = self.data["fault"]
        self.assertEqual(fault["beforeRestart"], [0, 0, 0])
        self.assertEqual(fault["afterRestart"], [fixture.COUNT] * 3)
        self.assertEqual(fault["checkpoint"], fixture.COUNT)


if __name__ == "__main__":
    unittest.main()
