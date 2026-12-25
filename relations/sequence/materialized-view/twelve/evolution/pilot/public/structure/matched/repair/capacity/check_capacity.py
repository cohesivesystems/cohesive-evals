"""Verify the published packet and grading differences without a controller or database."""
import unittest
from pathlib import Path

from cohesive_evals.evidence import read_json, sha


class CapacityChecks(unittest.TestCase):
    """Check the archived repeat independently of the private packet builder."""

    def test_repeat(self):
        """Preserve every assignment and application and verify the added boundary check."""
        here = Path(__file__).resolve().parent
        manifest = read_json(here/"manifest.json")
        parent = here.parent/"manifest.json"
        old = read_json(parent)
        self.assertEqual(manifest["parent"], sha(parent))
        for path, digest in manifest["sealed"].items():
            self.assertEqual(sha(here/path), digest)
        for key in ("binary", "model", "tokens", "seconds", "image"):
            self.assertEqual(manifest[key], old[key])
        self.assertEqual(manifest["feeds"]["Conventional"], old["feeds"]["Conventional"])
        self.assertEqual(len(manifest["records"]), 48)
        for before, after in zip(old["records"], manifest["records"], strict=True):
            for key in ("name", "arm", "case", "condition", "repeat", "original", "lines", "images"):
                self.assertEqual(before[key], after[key])
            self.assertEqual(before["files"].keys(), after["files"].keys())
            changed = {k for k, v in before["files"].items() if after["files"][k] != v}
            expected = {"prompt.md"}
            if after["arm"] == "Cohesive":
                expected.add("work/SDK.md")
            self.assertEqual(changed, expected)
            if after["case"] == "clean":
                self.assertEqual(after["baseline"], dict(kind="passed", passed=51, failed=None, reopened=True))
            else:
                self.assertEqual(before["baseline"], after["baseline"])
        prior = read_json(here/"control.json")
        self.assertEqual(prior["sdk"], old["sdk"])
        self.assertEqual(prior["outcome"]["failed"], "EV-17-3")
        self.assertEqual(prior["outcome"]["passed"], 50)


    def test_author_archive(self):
        """Recompute source identity, pre-edit localization, activity seals and observed grade prefixes."""
        import json
        from capacity_study import IDS
        from symptoms import diagnose

        here = Path(__file__).resolve().parent
        manifest = read_json(here/"manifest.json")
        archive = read_json(here/"results/results.json")
        activity = read_json(here/"activity.json")
        self.assertEqual(archive["manifest"], sha(here/"manifest.json"))
        self.assertEqual(set(activity), {row["name"] for row in manifest["records"]})
        for slot, result in zip(manifest["records"], archive["runs"], strict=True):
            name = slot["name"]
            self.assertEqual(result["name"], name)
            self.assertEqual(result["seal"]["initial"], slot["files"]["work/Search.cs"])
            self.assertEqual(result["seal"]["diagnosis"], activity[name]["diagnosis"]["events"])
            self.assertEqual(result["source"], sha(here/"results"/(name+".cs")))
            self.assertEqual(result["charged"], result["review"]["charged"] + result["repair"]["charged"])
            answer = json.dumps({"findings": result["findings"]})
            self.assertEqual(result["detection"], diagnose(answer, slot["lines"]))
            grade = result["grade"]
            if grade["kind"] == "passed":
                self.assertEqual(grade, dict(kind="passed", passed=len(IDS), failed=None, reopened=True))
            elif grade["kind"] == "behavior":
                self.assertEqual(grade["failed"], IDS[grade["passed"]])
            else:
                self.assertIn(grade["kind"], ("build", "runtime", "unsupported", "readback"))


if __name__ == "__main__":
    unittest.main()
