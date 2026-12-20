"""Check I7.4 boundary observations, behavioral controls and archived parent identity."""

import unittest

from qualify_freshness import HERE, SDK, controls, oracle, parent, read_json, sha
from prepare_freshness import HISTORY


class FreshnessTests(unittest.TestCase):
    """Keep clock, source ledger and carried schedules independent of both references."""

    def test_closed_open(self):
        """One proposal expires between adjacent evaluations of the same order revision."""
        self.assertEqual(oracle.END - oracle.START, 86400)
        partner = oracle.old.P11
        before = oracle.classified(14, oracle.END - 1, [oracle.PROPOSAL, partner], oracle.NOTES, None)
        at = oracle.classified(14, oracle.END, [partner], oracle.NOTES, "expired")
        self.assertEqual(before["revision"], at["revision"])
        self.assertEqual(before["date"]["alternatives"], [at["date"]["winner"]])
        self.assertEqual(before["note"], at["note"])
        self.assertNotIn("excluded", before["date"])
        self.assertEqual(at["date"]["excluded"], [dict(source="planning", reason="expired")])

    def test_no_candidate(self):
        """The ordinary order has no fallback. An excluded proposal still gets a reason."""
        result = oracle.classified(3, oracle.END, [], [], "ordinary")
        self.assertIsNone(result["date"]["winner"])
        self.assertEqual(result["date"]["reason"], "absent")
        self.assertEqual(result["date"]["excluded"], [dict(source="planning", reason="ordinary")])
        self.assertNotIn("excluded", result["note"])

    def test_behavioral_only(self):
        """Registration failures, infrastructure and unrelated checks must never kill a control."""
        for kind in ("setup", "unsupported", "build", "passed", "behavioral"):
            with self.assertRaises(RuntimeError):
                parent.validate("ordinary", dict(kind=kind, assertion="boundary"), "ordinary")

    def test_evidence(self):
        """Require identical positive schedules, one named failure per mutation and all retained grades."""
        expected = {"ordinary": "ordinary", "inclusive": "boundary", "omit": "before",
                    "changed-retry": "same/time", "current-clock": "as-of/1800086399"}
        for arm, store in (("cohesive", "postgres"), ("conventional", "conventional")):
            with self.subTest(arm=arm):
                prior = read_json(HISTORY / f"{arm}-results.json")
                result = read_json(HERE / f"{arm}-results.json")
                self.assertEqual((result["arm"], result["kind"]), (arm, "passed"))
                self.assertEqual(result["sdk"], SDK if arm == "cohesive" else None)
                self.assertEqual(result["parent"], sha(HISTORY / f"{arm}-results.json"))
                self.assertEqual(result["retained"], dict(history=prior["cases"]["reference"], earlier=prior["retained"]))
                self.assertEqual(result["cases"]["reference"], dict(kind="passed", restarts=2, legacy=10,
                    boundary=[1800086399, 1800086400, 1800086401], latestPartner=12, serviceClasses=2))
                self.assertEqual({k: v[-1] for k, v in controls(store).items()}, expected)
                self.assertEqual(set(result["cases"]), set(expected) | {"reference"})
                for name, label in expected.items():
                    parent.validate(name, result["cases"][name], label)
                for name, digest in result["inputs"].items():
                    self.assertEqual(sha(HERE / name), digest, name)
