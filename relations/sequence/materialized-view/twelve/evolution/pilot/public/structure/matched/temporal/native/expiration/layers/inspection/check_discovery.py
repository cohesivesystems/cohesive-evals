"""Verify the unprompted comparison and regenerate its matched summary offline."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_pointer
from discovery import BASE, HERE, schedule

ARMS = ("Conventional", "Cohesive", "Inspection")


def summary(rows):
    """Use the pointer experiment's endpoints with the inspection condition in third position."""
    with patch.object(check_pointer, "ARMS", ARMS):
        return check_pointer.summary(rows)


class DiscoveryChecks(unittest.TestCase):
    """Require byte-identical prompts, unchanged code, complete accounting and exact grades."""

    def test_packets(self):
        """Allow only two documentation changes and check the inspection against the original sources."""
        previous = read_json(BASE / "reading.json")
        manifest = read_json(HERE / "reading.json")
        self.assertEqual(manifest["previous"], sha(BASE / "reading.json"))
        for key in ("model", "binary", "answers", "script"):
            self.assertEqual(previous[key], manifest[key])
        for file, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE / file), digest)
        plan = (HERE / "Search.plan.txt").read_text()
        for field in ("EquipmentAssignment.AssignedAt", "EquipmentName.ExpiresAt", "EquipmentName.Market"):
            self.assertIn(field, plan)
        self.assertNotIn("UnitName", plan)
        self.assertNotIn("MarketName", plan)
        for old, row in zip(schedule(previous), manifest["records"], strict=True):
            expected = dict(old["files"])
            if old["condition"] == "Inspection":
                self.assertNotEqual(expected["work/SDK.md"], row["files"]["work/SDK.md"])
                expected["work/SDK.md"] = row["files"]["work/SDK.md"]
                expected["work/Search.plan.txt"] = sha(HERE / "Search.plan.txt")
            self.assertEqual(row, dict(old, files=expected))

    def test_archive(self):
        """Recompute the original exact grades, cost and matched effects without any transcripts."""
        with patch.object(check_pointer, "HERE", HERE), patch.object(check_pointer, "ARMS", ARMS):
            check_pointer.PointerChecks.test_results(self)
        for row in read_json(HERE / "reviews.json")["runs"]:
            self.assertEqual(row["exposed"], any(row["retrieved"].values()))
            self.assertEqual(set(row["retrieved"]), {"original", "guide", "plan"})
            self.assertEqual(row["stop"], "completed")


if __name__ == "__main__":
    unittest.main()
