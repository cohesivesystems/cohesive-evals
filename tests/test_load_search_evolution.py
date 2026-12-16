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
        self.assertEqual(self.data["sdk"], "5d2425c6a882ba8bc93de68b6c6be536103d2ef5")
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


class EvolutionPilotTests(unittest.TestCase):
    """Check the frozen author schedule and separation from the grader."""

    @classmethod
    def setUpClass(cls):
        """Read the checked-in hashes without importing live model controllers."""
        cls.pilot = read_json(HERE / "pilot/manifest.json")
        cls.qualified = read_json(HERE / "qualified.json")["conditions"]

    def test_packets(self):
        """Pin each independent starter to the preceding pass and only expose public files."""
        self.assertEqual(self.pilot["sdk"], self.qualified["sdk"])
        self.assertEqual(len(self.pilot["packets"]), 14)
        for arm in ("Conventional", "Cohesive"):
            expected = {"prompt.md", "request.md", "work/Search.cs", "work/Search.csproj",
                        "work/packages.lock.json", "work/SchemaChanges.cs", "work/Contract.cs"}
            if arm == "Cohesive":
                expected.add("work/SDK.md")
            for stage in range(8, 15):
                packet = self.pilot["packets"][f"{arm}{stage}"]
                self.assertEqual(set(packet), expected)
                cases = self.qualified["cases"]
                self.assertEqual(packet["work/Search.cs"], cases[f"{arm.lower()}{stage - 1}"]["source"])
                self.assertEqual(packet["work/Contract.cs"], cases[f"{arm.lower()}{stage}"]["contract"])
        feeds = self.pilot["feeds"]
        self.assertEqual(feeds["Conventional"],
                         {k: v for k, v in feeds["Cohesive"].items() if not k.startswith("lib/")})
        self.assertFalse(any("Testing" in k or "LoadSearch" in k for k in feeds["Cohesive"]))

    def test_schedule(self):
        """Count shared starts once and prevent crossover between models, arms or chains."""
        turns = self.pilot["schedule"]
        self.assertEqual(len(turns), 52)
        seen = set()
        for turn in turns:
            provider, arm, mode, stage = turn["name"].split("-")
            self.assertIn(provider, ("gpt", "claude"))
            self.assertIn(arm, ("Conventional", "Cohesive"))
            self.assertIn(int(stage), range(8, 15))
            self.assertEqual((provider, arm, int(stage)), (turn["provider"], turn["arm"], turn["stage"]))
            self.assertIn(mode, ["shared"] if stage == "8" else ["independent", "cumulative"])
            if mode == "cumulative":
                previous = "shared" if stage == "9" else mode
                self.assertEqual(turn["previous"], f"{provider}-{arm}-{previous}-{int(stage) - 1}")
                self.assertIn(turn["previous"], seen)
            else:
                self.assertIsNone(turn["previous"])
            self.assertNotIn(turn["name"], seen)
            seen.add(turn["name"])

    def test_live_receipts(self):
        """Require a sealed source for every slot and preserve cumulative ancestry at budget stops."""
        directory = HERE / "pilot/results"
        data = read_json(directory / "results.json")
        self.assertEqual(data["manifest"], sha(HERE / "pilot/manifest.json"))
        self.assertEqual(data["qualification"], sha(HERE / "qualified.json"))
        for path, digest in data["scripts"].items():
            self.assertEqual(digest, sha(HERE / "pilot" / path))
        submissions = {}
        probes = {"replay": set(), "arrays": set()}
        for entry, row in zip(self.pilot["schedule"], data["runs"], strict=True):
            name = entry["name"]
            self.assertEqual(name, row["name"])
            source = directory / (name + ".cs")
            self.assertEqual(sha(source), row["source"])
            packet = self.pilot["packets"][entry["arm"] + str(entry["stage"])]
            previous = entry["previous"]
            initial = submissions[previous] if previous else packet["work/Search.cs"]
            self.assertEqual(row["initial"], initial)
            submissions[name] = row["source"]
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))
            if row["stop"] == "token-budget":
                self.assertGreaterEqual(row["charged"], self.pilot["tokens"])
            self.assertEqual("replay" in row, entry["stage"] >= 10)
            self.assertEqual("arrays" in row, row.get("replay", {}).get("kind") == "unsupported")
            schedule = self.qualified["cases"][entry["arm"].lower() + str(entry["stage"])]["passed"]
            for label in ("replay", "arrays"):
                if label in row:
                    probes[label].add(row[label]["probe"])
            for result in [row] + [row[label] for label in probes if label in row]:
                if result["kind"] == "passed":
                    self.assertEqual(result["passed"], len(schedule))
                    self.assertIsNone(result["failed"])
                    self.assertTrue(result["reopened"])
                elif result["kind"] == "behavior":
                    self.assertEqual(result["failed"], schedule[result["passed"]])
                else:
                    self.assertIn(result["kind"], ("build", "runtime", "unsupported", "readback"))
                    self.assertIsNone(result["failed"])
        self.assertEqual(len(submissions), 52)
        self.assertEqual({len(values) for values in probes.values()}, {1})
