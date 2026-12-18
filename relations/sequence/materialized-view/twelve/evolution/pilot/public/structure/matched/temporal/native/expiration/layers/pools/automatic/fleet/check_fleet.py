"""Check offline provenance for the fleet controls and any published author checkpoints."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from fleet import BASE, FAULTS, HERE, IDS, starter
from fleet_study import study


class FleetChecks(unittest.TestCase):
    """Validate matched packet identities, controls and both checkpoint hashes."""

    def test_inputs(self):
        """Keep all non-task files unchanged and check the precise first failure of each starter."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        for key in ("sdk", "model", "image", "binary", "feeds", "tokens", "seconds"):
            self.assertEqual(old[key], current[key])
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        self.assertEqual(len(current["records"]), 16)
        self.assertEqual(len({r["scorer"] for r in current["records"]}), 1)
        for slot, row, prior in zip(study.schedule(), current["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            self.assertEqual(row["files"].keys(), prior["files"].keys())
            self.assertEqual({k for k, v in row["files"].items() if prior["files"][k] != v},
                             {"work/Search.cs", "prompt.md"})
            self.assertEqual(row["images"], prior["images"])
            self.assertEqual(row["positive"], dict(kind="passed", passed=len(IDS), failed=None, reopened=True))
            self.assertEqual(row["control"]["passed"], 90)
            self.assertEqual(row["control"]["failed"], "EV-24-1")

    def test_references(self):
        """Check the measured references against the same source and scorer as every slot."""
        refs = read_json(HERE / "references.json")
        for slot in read_json(HERE / "manifest.json")["records"]:
            ref = refs[slot["arm"]]
            self.assertEqual(ref["source"], slot["reference"])
            self.assertEqual(ref["scorer"], slot["scorer"])
            self.assertEqual(ref["kind"], "passed")
            self.assertTrue(ref["reopened"])
            self.assertTrue(0 < ref["bytes24"] <= 16 * 1024 * 1024)
            self.assertGreater(ref["ticks24"], 0)

    def test_faults(self):
        """Each targeted mutation must reach its intended obligation."""
        for fault, row in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            self.assertEqual(fault[:3], (row["name"], row["arm"], row["failed"]))

    @unittest.skipUnless((HERE / "results/results.json").exists(), "local qualification only")
    def test_submissions(self):
        """Reuse the historical budget, scope, hash and outcome checks on the extended schedule."""
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter)):
            check_expiry.ExpirationChecks.test_results(self)

        from fleet_results import summarize

        rows = read_json(HERE / "results/results.json")["runs"]
        expected = [(row["name"], phase, row[phase]["source"]) for row in rows
                    for phase in ("draft", "final") if row[phase]["kind"] == "passed"]
        observations = read_json(HERE / "measurements.json")
        for item, key in zip(observations, expected, strict=True):
            self.assertEqual((item["name"], item["phase"], item["source"]), key)
            self.assertTrue(0 <= item["allocatedBytes"] <= 16 * 1024 * 1024)
            self.assertGreater(item["elapsedTicks"], 0)
        self.assertEqual(read_json(HERE / "summary.json"), summarize())


if __name__ == "__main__":
    unittest.main()
