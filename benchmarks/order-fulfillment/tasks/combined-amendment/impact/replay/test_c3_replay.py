"""Validate replay inputs, every recorded decision, inherited assignments and control failures."""

import unittest

from run_replay import HERE, MANIFEST, SCHEDULE, c3, read_json, sha


class ReplayTests(unittest.TestCase):
    """Compare the new SDK against the sealed C3 observations without updating the baseline."""

    @classmethod
    def setUpClass(cls):
        """Load the two runs and the original answer table once."""
        cls.result = read_json(HERE / "results.json")
        cls.original = read_json(c3.HERE / "results.json")
        cls.baseline = cls.original["references"]["cohesive"]

    def test_inputs(self):
        """Reject a different C3 grader, different application edits or a different package closure."""
        self.assertEqual(self.result["manifest"], MANIFEST)
        for name in ("Impact.cs", "run_replay.py", "../results.json"):
            self.assertEqual(self.result["inputs"][name], sha(HERE / name))
        for name, digest in self.original["inputs"].items():
            self.assertEqual(sha(c3.HERE / name), digest, name)
        self.assertEqual(self.result["originalSource"], self.baseline["source"])
        self.assertNotEqual(self.result["source"], self.baseline["source"])

    def test_cases(self):
        """Require original per-profile plans, zero attempts, matching tables and unchanged handoffs."""
        self.assertEqual(self.result["kind"], "passed")
        self.assertEqual(self.result["priorSource"], self.baseline["priorSource"])
        self.assertEqual(set(self.result["runs"]), set(self.baseline["runs"]))
        count = 0
        for current, sequence in SCHEDULE.items():
            new = self.result["runs"][str(current)]
            old = self.baseline["runs"][str(current)]
            for key in ("parent", "schedule", "profiles", "attempts"):
                self.assertEqual(new[key], old[key])
            count += sum(len(new["profiles"][name]["plans"]) for name in sequence)
        self.assertEqual(count, 19)

    def test_execution(self):
        """The new source must reproduce all five assignments and the original C1 upgrade."""
        actual = self.result["inherited"]
        self.assertEqual(actual["source"], self.result["source"])
        self.assertEqual(actual["upgrade"], self.baseline["inherited"]["upgrade"])
        self.assertEqual(actual["assignments"], self.baseline["inherited"]["assignments"])

    def test_controls(self):
        """A failure must be the same named behavioral mismatch, including its observed value."""
        self.assertEqual(set(self.result["controls"]), {"preference", "probe"})
        for name, result in self.result["controls"].items():
            self.assertEqual(result["kind"], "behavioral")
            self.assertEqual(dict(arm="cohesive", **result), self.original["controls"][name])


if __name__ == "__main__":
    unittest.main()
