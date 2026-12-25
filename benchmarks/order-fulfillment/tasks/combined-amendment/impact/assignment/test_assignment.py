"""Verify the shared assignment replay against the sealed C3 responses and deliberately broken cases."""

import unittest

from run_assignment import HERE, MANIFEST, SCHEDULE, c3, read_json, sha


class AssignmentReplayTests(unittest.TestCase):
    """Check lineage, behavior and inherited live assignments independently of the SDK."""

    @classmethod
    def setUpClass(cls):
        """Load the recorded grade and two preceding comparisons."""
        cls.result = read_json(HERE / "results.json")
        cls.previous = read_json(c3.HERE / "replay/results.json")
        cls.original = read_json(c3.HERE / "results.json")

    def test_seals(self):
        """Reject changes to code, event expectations, controls or the qualified package manifest."""
        self.assertEqual(self.result["manifest"], MANIFEST)
        self.assertEqual(self.result["previousSource"], self.previous["source"])
        self.assertNotEqual(self.result["source"], self.previous["source"])
        for name in ("Impact.cs", "assignment.patch", "preference.patch", "probe.patch",
                     "run_assignment.py", "../replay/results.json", "../results.json", "../check_inherited.py"):
            self.assertEqual(sha(HERE / name), self.result["inputs"][name], name)
        for name, digest in self.original["inputs"].items():
            self.assertEqual(sha(c3.HERE / name), digest, name)

    def test_forecasts(self):
        """Require the original policy schedule, plans, restored database lineage and silence checks."""
        self.assertEqual(self.result["kind"], "passed")
        self.assertEqual(self.result["priorSource"], self.previous["priorSource"])
        self.assertEqual(set(self.result["runs"]), set(self.previous["runs"]))
        count = 0
        for revision, schedule in SCHEDULE.items():
            run = self.result["runs"][str(revision)]
            prior = self.original["references"]["cohesive"]["runs"][str(revision)]
            self.assertEqual(run["schedule"], list(schedule))
            self.assertEqual(run["parent"], prior["parent"])
            self.assertEqual(run["attempts"], [])
            self.assertEqual(run["profiles"], prior["profiles"])
            count += sum(len(run["profiles"][policy]["plans"]) for policy in schedule)
        self.assertEqual(count, 19)

    def test_inherited_assignments(self):
        """Live results on separate restores must match all previous assignments and the ingestion upgrade."""
        actual = self.result["inherited"]
        self.assertEqual(actual["source"], self.result["source"])
        self.assertEqual(actual["upgrade"], self.previous["inherited"]["upgrade"])
        self.assertEqual(actual["assignments"], self.previous["inherited"]["assignments"])
        self.assertEqual(len(actual["assignments"]), 5)

    def test_controls(self):
        """Require both rebased controls to fail for precisely the original reasons."""
        self.assertEqual(set(self.result["controls"]), {"preference", "probe"})
        for name, fault in self.result["controls"].items():
            self.assertEqual(fault["kind"], "behavioral")
            self.assertEqual(fault, self.previous["controls"][name])


if __name__ == "__main__":
    unittest.main()
