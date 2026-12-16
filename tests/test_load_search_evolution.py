"""Validate the paired evolution evidence and its stage boundaries without live databases."""
from pathlib import Path
import re
import unittest

from cohesive_evals.evidence import read_json, sha

BASE = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
HERE = BASE / "twelve/evolution"
INHERITED = [
    "page", "collections", "shared", "late", "chain", "reassign", "move", "retry",
    "recovery", "overflow", "rebuild", "siblings", "move-delete", "fanout-retry",
]


class EvolutionQualificationTests(unittest.TestCase):
    """Reject incomplete clean runs, stale inputs and defects failing for the wrong reason."""

    @classmethod
    def setUpClass(cls):
        """Read the committed qualification independently of the launcher's import path."""
        cls.report = read_json(HERE / "qualified.json")
        cls.data = cls.report["conditions"]

    def test_provenance(self):
        """Require the SDK fix, stage sources, scorer, controls and inherited fixtures."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.data["sdk"], "8944062bcdc3d1a26c58f715113ee14846af3854")
        paths = set(HERE.glob("*.py")) | set(HERE.glob("*.cs"))
        paths.update(HERE.glob("*/*.cs"))
        paths.update(HERE.glob("cases/*.cs.txt"))
        paths.update(HERE / name for name in ("requirements.md", "obligations.md"))
        paths.update(BASE / name for name in ("LoadSearch.csproj", "qualify.py"))
        paths.update(HERE.parent / name for name in (
            "scorer/Schema.cs", "authors/Holdout.cs.txt", "Contract.cs", "references/Conventional.cs",
            "references/current/Cohesive.cs", "indexed_sources.py", "compare.py", "qualify.py"))
        self.assertEqual(self.data["inputs"], {str(p.relative_to(BASE)): sha(p) for p in paths})

    def test_stage_pairs(self):
        """Verify cumulative cases, identical contracts and the first failing mutant observation."""
        ids = re.findall(r"^\| (EV-(BASE|\d+)-\d+) ", (HERE / "obligations.md").read_text(), re.MULTILINE)
        self.assertEqual(len(ids), 24)
        self.assertEqual(len({name for name, _ in ids}), len(ids))
        cases = self.data["cases"]
        self.assertEqual(len(cases), 30)
        targets = dict(enumerate(
            ["EV-08-2", "EV-09-1", "EV-10-1", "EV-11-1", "EV-12-2", "EV-13-3", "EV-14-2"], 8))
        for stage in range(7, 15):
            expected = INHERITED + [name for name, number in ids
                                    if stage >= (8 if number == "BASE" else int(number))]
            conventional = cases[f"conventional{stage}"]
            cohesive = cases[f"cohesive{stage}"]
            self.assertNotEqual(conventional["source"], cohesive["source"])
            for arm in ("conventional", "cohesive"):
                key = f"{arm}{stage}"
                clean = cases[key]
                self.assertTrue(clean["reopened"])
                self.assertEqual(clean["passed"], expected)
                self.assertEqual(clean["unexecuted"], [])
                self.assertIsNone(clean["failed"])
                self.assertIsNone(clean["fault"])
                for field in ("contract", "scorer"):
                    self.assertEqual(clean[field], conventional[field])
                if stage == 7:
                    continue
                control = cases[key + "_fault"]
                self.assertNotEqual(clean["source"], control["source"])
                for field in ("contract", "scorer"):
                    self.assertEqual(clean[field], control[field])
                self.assertTrue(control["fault"])
                self.assertTrue(control["reason"])
                self.assertEqual(control["failed"], targets[stage])
                position = expected.index(targets[stage])
                self.assertEqual(control["passed"], expected[:position])
                self.assertEqual(control["unexecuted"], expected[position + 1:])
