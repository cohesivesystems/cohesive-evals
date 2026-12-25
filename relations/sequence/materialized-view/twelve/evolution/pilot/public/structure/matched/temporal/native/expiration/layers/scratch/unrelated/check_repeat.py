"""Check the repeated cohort against the original packet hashes and independent answer key."""
import unittest
from unittest.mock import patch

import check_scratch
from cohesive_evals.evidence import read_json, sha
from rerun import HERE


class RepeatChecks(unittest.TestCase):
    """Keep the prior failure diagnostic separate from fresh matched reviews."""

    def test_inputs(self):
        """Only the Relations assembly and its XML may differ in the reviewer inputs."""
        original = HERE.parent / "manifest.json"
        old = read_json(original)
        new = read_json(HERE / "manifest.json")
        self.assertEqual(new["previous"], sha(original))
        self.assertEqual(new["sdk"], (HERE / "sdk.txt").read_text().strip())
        for field in ("records", "model", "binary", "image", "postgres", "tokens", "seconds", "sealed"):
            self.assertEqual(new[field], old[field])
        for path, digest in new["repeatFiles"].items():
            self.assertEqual(sha(HERE / path), digest)
        self.assertEqual(new["feeds"].keys(), old["feeds"].keys())
        self.assertEqual(new["feeds"]["Conventional"], old["feeds"]["Conventional"])
        before = old["feeds"]["Cohesive"]
        after = new["feeds"]["Cohesive"]
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual({k for k in before if before[k] != after[k]},
                         {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"})

    def test_drafts(self):
        """Link local diagnostics to exactly the earlier sessions with the missing-table error."""
        previous = read_json(HERE.parent / "reviews.json")["runs"]
        affected = [r["name"] for r in previous if any("unregistered UnitName" in f for f in r["failures"])]
        self.assertCountEqual(affected, [r["name"] for r in read_json(HERE / "diagnostic.json")])

    def test_prior_sdk(self):
        """The diagnostic must exercise the exact same eight submitted Cohesive checks."""
        diagnostic = read_json(HERE / "prior_sdk.json")
        previous = read_json(HERE.parent / "manifest.json")
        self.assertEqual(diagnostic["sdk"], previous["sdk"])
        rows = read_json(HERE / "reviews.json")["runs"]
        current = [r for r in rows if r["arm"] == "Cohesive"]
        self.assertEqual(len(current), 8)
        for prior, row in zip(diagnostic["runs"], current, strict=True):
            self.assertEqual(prior["name"], row["name"])
            self.assertEqual(prior["files"], row["replay"]["files"])

    def test_archive(self):
        """Apply the original answer, file and cost checks to the fresh archive."""
        with patch.object(check_scratch, "HERE", HERE):
            check_scratch.ScratchChecks("test_archive").test_archive()


if __name__ == "__main__":
    unittest.main()
