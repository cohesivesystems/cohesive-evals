"""Verify the native stage 24 repeat against the exact original packets and grader."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_fleet
import fleet_results
from counts_study import HERE, FAULTS, prior, study


class CountsChecks(unittest.TestCase):
    """Make assignment drift, scorer changes and checkpoint mismatches visible offline."""

    def test_packets(self):
        """Permit only the approved SDK library, XML and guide changes."""
        old = read_json(prior.HERE / "manifest.json")
        new = read_json(HERE / "manifest.json")
        for root, doc in ((prior.HERE, old), (HERE, new)):
            for path, digest in doc["sealed"].items():
                self.assertEqual(sha(root / path), digest)
        self.assertEqual(new["previous"], sha(prior.HERE / "manifest.json"))
        self.assertEqual(new["sdk"], (HERE / "sdk.txt").read_text().strip())
        for field in ("model", "binary", "image", "tokens", "seconds"):
            self.assertEqual(new[field], old[field])
        self.assertEqual(new["feeds"]["Conventional"], old["feeds"]["Conventional"])
        before = old["feeds"]["Cohesive"]
        after = new["feeds"]["Cohesive"]
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual({k for k in before if before[k] != after[k]},
                         {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"})
        for slot, a, b in zip(study.schedule(), old["records"], new["records"], strict=True):
            self.assertEqual(a["starter"], sha(prior.starter(None, slot)))
            if slot["arm"] == "Conventional":
                self.assertEqual(a, b)
            else:
                self.assertEqual(b, dict(a, files=b["files"], reference=b["reference"]))
                self.assertEqual(a["files"].keys(), b["files"].keys())
                self.assertEqual({k for k in a["files"] if a["files"][k] != b["files"][k]}, {"work/SDK.md"})

    def test_controls(self):
        """Check reference measurements and named fault failures on the repeated driver."""
        with patch.object(check_fleet, "HERE", HERE), patch.object(check_fleet, "FAULTS", FAULTS):
            check_fleet.FleetChecks.test_references(self)
            check_fleet.FleetChecks.test_faults(self)

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Recompute the paired comparisons and source identities with the original tests."""
        with patch.object(check_fleet, "HERE", HERE), patch.object(fleet_results, "HERE", HERE):
            check_fleet.FleetChecks.test_submissions(self)
        sources = read_json(HERE / "results/results.json")["runs"]
        names = [row["name"] for row in sources if row["arm"] == "Cohesive"]
        for name, item in zip(names, read_json(HERE / "adoption.json"), strict=True):
            self.assertEqual(item["name"], name)
            for phase in ("draft", "final"):
                source = (HERE / "results" / f"{name}-{phase}.cs").read_text()
                self.assertEqual(item[phase]["apiInSource"], "IncrementalGroups" in source)
                self.assertTrue(all(isinstance(value, bool) for value in item[phase].values()))


if __name__ == "__main__":
    unittest.main()
