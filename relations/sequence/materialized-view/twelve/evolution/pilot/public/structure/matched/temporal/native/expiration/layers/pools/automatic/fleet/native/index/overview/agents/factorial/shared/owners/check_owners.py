"""Verify SDK-only changes and apply the original paired evidence checks to the fresh cohort."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_sharing
import sharing_results
from owner_results import adoption
from owner_study import FAULTS, HERE, INDEX, context, prior, schedule, starter


class OwnerChecks(unittest.TestCase):
    """Reject drift in discovery inputs, inherited application sources, scoring or delivery."""

    def test_inputs(self):
        """Require identical starters, task prompts and scorer with only the declared SDK changes."""
        data = read_json(HERE / "manifest.json")
        previous = prior.HERE / "manifest.json"
        old = read_json(previous)
        self.assertEqual(data, dict(old, previous=sha(previous), records=data["records"], feeds=data["feeds"],
                                    sealed=data["sealed"], sdk=(HERE / "sdk.txt").read_text().strip()))
        for path, digest in data["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        for arm, before in old["feeds"].items():
            after = data["feeds"][arm]
            self.assertEqual(before.keys(), after.keys())
            self.assertEqual({p for p in before if before[p] != after[p]},
                             {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"}
                             if arm == "Cohesive" else set())
        refs = read_json(HERE / "references.json")
        self.assertEqual(len(data["records"]), 16)
        for slot, row, prev in zip(schedule(), data["records"], old["records"], strict=True):
            self.assertEqual(row, dict(prev, files=row["files"], reference=row["reference"]))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            self.assertEqual(row["files"].keys(), prev["files"].keys())
            changed = {p for p in row["files"] if row["files"][p] != prev["files"][p]}
            if slot["arm"] == "Cohesive":
                self.assertEqual(changed, {"work/SDK.md", "work/AGENTS.md"})
                self.assertEqual(row["files"]["work/AGENTS.md"], sha(INDEX))
            else:
                self.assertEqual(row, prev)
            ref = refs[slot["arm"]]
            self.assertEqual(ref["source"], row["reference"])
            self.assertEqual(ref["scorer"], row["scorer"])
            self.assertTrue(ref["reopened"] and ref["kind"] == "passed")
            self.assertTrue(0 < ref["bytes25"] <= 16 * 1024 * 1024)

    def test_faults(self):
        """Check that each seeded failure reaches the intended independent check."""
        for fault, row in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            self.assertEqual(fault[:3], (row["name"], row["arm"], row["failed"]))

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Recheck receipts, grade prefixes, cumulative scope and summary against fresh evidence."""
        with (patch.object(check_sharing, "HERE", HERE), patch.object(sharing_results, "HERE", HERE),
              patch.object(context, "INDEX", INDEX)):
            check_sharing.SharingChecks.test_results(self)
        self.assertEqual(adoption(), read_json(HERE / "adoption.json"))


if __name__ == "__main__":
    unittest.main()
