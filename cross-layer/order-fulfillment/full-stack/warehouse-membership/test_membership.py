"""Check the public pilot evidence and the verifier's failure classifications without an author or Docker."""
from pathlib import Path
import unittest
from unittest.mock import Mock

from cohesive_evals.evidence import read_json, sha
from verify_membership import SCENARIOS, WrongObservation, evaluate

HERE = Path(__file__).resolve().parent


class MembershipTests(unittest.TestCase):
    """Keep authorization outcomes separate from race barriers, test setup and source provenance."""

    def test_missing_barrier_cannot_prove_denial(self):
        """Do not award credit for an ordering that could not be observed."""
        for label in ("database-lock-admission", "pending.revocation"):
            run = Mock(side_effect=WrongObservation(label, "blocked", None))
            self.assertEqual(evaluate(run, "removal"), dict(kind="unsupported", barrier=label))
        self.assertEqual("setup", evaluate(Mock(side_effect=OSError()), "removal")["kind"])

    def test_stale_grants_are_behavioral_failures(self):
        """A real forbidden admission or disclosure must stay a named behavioral failure."""
        controls = read_json(HERE / "results/stale.json")
        for name, result in controls.items():
            error = WrongObservation(result["assertion"], result["expected"], result["observed"])
            self.assertEqual(result, evaluate(Mock(side_effect=error), name))
            self.assertEqual(403, result["expected"][0])
            self.assertEqual(200 if name == "read_race" else 202, result["observed"][0])

    def test_recorded_submissions(self):
        """Verify retained dispatch and source hashes, token accounting and complete case coverage."""
        for arm in ("conventional", "cohesive", "cohesive-mcp"):
            with self.subTest(arm=arm):
                folder = HERE / "results" / arm
                report = read_json(folder / "public.json")
                pins = read_json(HERE / "pins" / (arm + ".json"))
                self.assertEqual(pins["dispatchSha256"][arm], report["hashes"]["dispatch.json"])
                self.assertEqual(sha(folder / "submission.patch"), report["replaySha256"])
                charged = report["growth"] + report["usage"]["outputTokens"]
                self.assertEqual(charged, report["budget"]["charged"])
                self.assertEqual(max(0, charged - 60_000), report["budget"]["overrun"])
                checks = read_json(folder / "checks.json")
                self.assertEqual("passed", checks["submittedTests"])
                self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
                for scenario in checks["scenarios"].values():
                    self.assertEqual("passed", scenario["kind"])
                self.assertEqual(403, checks["scenarios"]["read_race"]["subsequent"])
