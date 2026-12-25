"""Audit committed evidence against the historical grader records and independent ledgers."""
from dataclasses import asdict
import hashlib
import json
import unittest

from prepare import HERE, SDK
from qualify import UPGRADE, grade, offline_release
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.oracles.remainder import Ledger, apply, serial_outcomes
from cohesive_evals.postgres import IMAGE

CARRIED = HERE / "evidence"
REFERENCE = HERE.parent / "evidence/cohesive"


class Qualification(unittest.TestCase):
    """Catch dropped checks, impossible winners, and changed evidence inputs offline."""

    @classmethod
    def setUpClass(cls):
        """Load the successful report and its independently graded counterpart."""
        cls.report = read_json(CARRIED / "report.json")
        cls.results = cls.report["conditions"]
        cls.original = read_json(REFERENCE / "checkpoint.json")

    def test_sources_and_checkpoint(self):
        """Bind the archived database, deployment inputs and migration to this run."""
        self.assertIs(self.report["passed"], True)
        self.assertEqual(self.report["postgresImage"], IMAGE)
        build = self.results["build"]
        self.assertEqual(build["sdk"], SDK)
        self.assertEqual(build["sources"], {p.name: sha(p) for p in HERE.glob("*.lean")})
        self.assertEqual(self.results["upgrade"], sha(UPGRADE))
        checkpoint = self.results["checkpoint"]
        self.assertEqual(checkpoint["databaseSha256"], sha(CARRIED / "database.dump"))
        for field in ("shipping", "details"):
            self.assertEqual(checkpoint[field], self.original[field])
        self.assertEqual(checkpoint["negative"]["assertion"], "entry/balance")
        self.assertEqual(checkpoint["negative"]["observed"][0], 404)
        self.assertNotEqual(checkpoint["pin"], self.results["pin"])
        self.assertEqual(self.results["rejectedUpgrades"], dict(
            deployment="unexpectedDeployment", state="unexpectedOrder", pending="pendingWork"))

    def test_release(self):
        """Match the original labels and recompute the complete expected state trace."""
        for stage in ("releaseBefore", "releaseAfter"):
            self.assertEqual(self.results[stage], self.original["releaseChecks"])
        paths, expected = offline_release.workload()
        digest = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
        self.assertEqual(self.results["retained"], dict(
            paths=len(paths), observations=sum(map(len, expected)), traceSha256=digest))

    def test_schedules(self):
        """Compare every named assertion and retry in order, accepting either legal race winner."""
        reference = read_json(REFERENCE / "repaired-grade.json")
        for record, original in zip(self.results["scenarios"], reference["scenarios"], strict=True):
            self.assertEqual({k: record[k] for k in original}, original)
            outcomes = {("ship-first" if ship == 200 else "cancel-first"): state
                        for ship, _, state in serial_outcomes()}
            variant = record["scenario"]
            legal = outcomes.values() if variant == "race" else [outcomes[variant]]
            self.assertIn((record["balance"], record["available"]),
                          [(grade.balance(state), state.available) for state in legal])
        self.assertEqual(self.results["eligibility"], read_json(REFERENCE / "eligibility.json"))

    def test_rollback(self):
        """Require both fault witnesses, the unchanged initial ledger and exactly one credit."""
        faults = self.results["faults"]
        self.assertEqual(set(faults), {"second_write", "commit_fault"})
        for fault in faults.values():
            self.assertEqual(fault["status"], 503)
            self.assertTrue(fault["witnessed"] and fault["rollback"])
            self.assertEqual(fault["restarted"], asdict(Ledger()))
            self.assertEqual(fault["duplicate"], asdict(apply(Ledger(), "cancel")[1]))
            self.assertEqual(set(fault["before"]), {"legacy", "widget"})
            self.assertEqual(fault["after"], {k: v + 1 for k, v in fault["before"].items()})


if __name__ == "__main__":
    unittest.main()
