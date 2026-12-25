"""Protect the independent impact ledger, deliberate defects and the carried evidence."""

import unittest

from prepare_preview import PREVIOUS
from qualify_preview import HERE, SDK, controls, oracle, parent, sha
from cohesive_evals.evidence import read_json


class PolicyPreviewTests(unittest.TestCase):
    """Pin changes and non-changes independently from both application implementations."""

    def report(self, instant, amended=False):
        """Expose human-readable keys instead of the opaque order IDs in the live run."""
        return oracle.expected(dict(zip(oracle.NORTH, oracle.NORTH)), amended, instant)["impact"]

    def test_impact(self):
        """A tie changes source alone and an expired alternative changes neither winner nor value."""
        report = self.report(oracle.NOW)
        first, manual, live, expired, equal = report["rows"]
        self.assertEqual((report["affected"], report["valueChanges"], report["sourceChanges"]), (2, 1, 2))
        self.assertEqual(first["after"]["winner"]["value"], "2027-02-16")
        self.assertEqual(manual["after"]["winner"], manual["before"]["winner"])
        self.assertEqual(manual["after"]["winner"]["actor"], "operator-a")
        self.assertEqual(live["before"]["alternatives"][0]["revision"], 909)
        self.assertEqual(live["after"]["excluded"], [{"source": "planning", "reason": "expired"}])
        self.assertEqual(expired["before"]["winner"], expired["after"]["winner"])
        self.assertEqual((equal["valueChanged"], equal["sourceChanged"]), (False, True))
        self.assertEqual(equal["before"]["winner"]["source"], "partner")
        self.assertEqual(equal["after"]["winner"]["source"], "planning")

    def test_cutoff(self):
        """Boundary expiry differs from an amendment, and the initial response is reproducible."""
        original = self.report(oracle.NOW)
        self.assertEqual(self.report(oracle.NOW + 1200)["affected"], 0)
        current = self.report(oracle.LATER, amended=True)
        self.assertEqual((current["affected"], current["valueChanges"], current["sourceChanges"]), (3, 2, 3))
        self.assertEqual(current["rows"][2]["after"]["winner"]["revision"], 910)
        self.assertEqual(current["rows"][2]["after"]["winner"]["value"], "2027-02-28")
        self.assertEqual(self.report(oracle.NOW), original)

    def test_evidence(self):
        """Require exact parent identity, snapshot comparisons, control kills and cumulative results."""
        faults = {"window": "initial/live", "latest": "pinned/live", "wrong-target": "commit/first",
                  "rewrite": "initial/no-write", "refetch": "initial/no-calls"}
        forecasts = [dict(revisions=[3, 7, 22, 3, 3], values=["first"], sources=["first", "equal"]),
                     dict(revisions=[3, 7, 23, 3, 3], values=["first", "live"], sources=["first", "live", "equal"])]
        for arm, store in (("cohesive", "postgres"), ("conventional", "conventional")):
            with self.subTest(arm=arm):
                prior = read_json(PREVIOUS / f"{arm}-results.json")
                report = read_json(HERE / f"{arm}-results.json")
                self.assertEqual((report["arm"], report["kind"]), (arm, "passed"))
                self.assertEqual(report["sdk"], SDK if arm == "cohesive" else None)
                self.assertEqual(report["parent"], sha(PREVIOUS / f"{arm}-results.json"))
                self.assertEqual(report["retained"], dict(rollout=prior["cases"]["reference"], earlier=prior["retained"]))
                self.assertEqual(report["cases"]["reference"], dict(kind="passed", approvals=forecasts, replayed=True,
                    cutoff=1800260000, updated=1800260120, provider=[["cartons", 0, "idle"]] * 3))
                self.assertEqual({key: edit[-1] for key, edit in controls(store).items()}, faults)
                self.assertEqual(set(report["cases"]), set(faults) | {"reference"})
                for name, label in faults.items():
                    parent.validate(name, report["cases"][name], label)
                for name, digest in report["inputs"].items():
                    self.assertEqual(sha(HERE / name), digest, name)
