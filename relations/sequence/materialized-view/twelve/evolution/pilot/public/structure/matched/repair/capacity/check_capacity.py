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


if __name__ == "__main__":
    unittest.main()
