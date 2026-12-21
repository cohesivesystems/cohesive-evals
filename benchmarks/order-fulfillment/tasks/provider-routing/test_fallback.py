"""Exercise the fallback oracle without launching a provider or a candidate."""

import unittest
from unittest.mock import patch

from fallback import verify_fallback as checks
from qualify_routing import INTENT, NORTH, SOUTH, v1


class FallbackTests(unittest.TestCase):
    """Protect double refusal, attempt ordering and immutable wire keys."""

    def audit(self, at, alternate_key="k"):
        """Replay refusal on both accounts, with the first proof available at tick two."""
        def trace(node):
            """Return a synthetic private history with the chosen second lookup time."""
            key = "k" if node == NORTH else alternate_key
            timeline = [(1, "POST", key), (2, "proof", key)] if node == NORTH else [
                (at, "GET", key), (4, "POST", key), (5, "proof", key)]
            return [[key, "order", INTENT["sku"], INTENT["quantity"]]], timeline

        with patch.object(checks, "history", side_effect=trace), patch.object(v1, "ledger", return_value=[]):
            checks.audit({NORTH: NORTH, SOUTH: SOUTH}, {NORTH: [], SOUTH: []},
                         {NORTH: ["order"], SOUTH: ["order"]}, {"order": (SOUTH, alternate_key)})

    def test_both_can_refuse_one_key(self):
        """The alternate can supply its own terminal refusal after the first."""
        self.audit(3)

    def test_lookup_before_first_proof_is_a_violation(self):
        """Even a read at the second provider needs proof from the first."""
        with self.assertRaises(v1.WrongObservation) as failure:
            self.audit(1)
        self.assertEqual(failure.exception.result["assertion"], "proof-before-crossing/order")

    def test_no_rotated_key_on_exhaustion(self):
        """The two negative decisions must be about the same original request."""
        with self.assertRaises(v1.WrongObservation) as failure:
            self.audit(3, "another")
        self.assertEqual(failure.exception.result["assertion"], "same-key")


class FallbackEvidenceTests(unittest.TestCase):
    """Require all four live schedules to belong to one immutable application per condition."""

    def checked(self, name):
        """Reject drift in pinned executable inputs or predecessor evidence."""
        report = checks.p1.read_json(checks.HERE / name)
        for path, digest in report["inputs"].items():
            self.assertEqual(checks.p1.sha(checks.HERE / path), digest, path)
        return report

    def test_all_references(self):
        """Reconcile positive commitments, refusals, lost replies and retained controls."""
        for arm in ("conventional", "cohesive", "alchemy"):
            with self.subTest(arm=arm):
                name = arm + "-results.json"
                parent = checks.p1.read_json(checks.p3.HERE / name)
                report = self.checked(name)
                self.assertEqual(report["arm"], arm)
                self.assertEqual(report["parent"], parent["application"])
                self.assertNotEqual(report["application"], report["parent"])
                self.assertEqual(report["handoff"], parent["handoff"])
                self.assertEqual(report["control"]["kind"], "behavioral")
                self.assertEqual(report["control"]["assertion"], "alternate-commit")
                self.assertEqual(report["control"]["observed"], [])
                self.assertEqual(report["fallback"], dict(
                    kind="passed", orders=7, kills=3, alternateWins=[SOUTH, NORTH],
                    declined=["limited", "both"], invalidProofs=["bad-key", "bad-code"],
                    commitments={NORTH: 6, SOUTH: 1}, release=SOUTH))
                for stage in ("capabilities", "preferences", "compensation"):
                    self.assertEqual(report[stage]["kind"], "passed")
                self.assertEqual(report["capabilities"]["commitments"], {NORTH: 5, SOUTH: 3})
                self.assertEqual(report["preferences"]["commitments"], {NORTH: 8, SOUTH: 3})
                self.assertEqual(report["compensation"]["lostReplies"], ["reserve", "release"])
                self.assertEqual(report["compensation"]["p1"]["kind"], "passed")
                self.assertEqual(sum(report["compensation"]["races"].values()), checks.race.ROUNDS)

    def test_early_lookup(self):
        """The live control changes call order while preserving the final commitments."""
        control = self.checked("early.json")
        self.assertEqual(control["parent"], self.checked("conventional-results.json")["application"])
        self.assertNotEqual(control["parent"], control["application"])
        self.assertEqual(control["early"], dict(kind="behavioral", assertion="proof-before-crossing",
                                                expected=True, observed=False))

    def test_offline_model(self):
        """The inspected declarations must be the same ones exercised by live delivery."""
        probe = self.checked("inspection.json")
        model = self.checked("cohesive-results.json")
        self.assertEqual(model["sdk"]["revision"], "f673f357b007c1789e00d07e8366fdc6961c6f69")
        self.assertEqual(model["sdk"]["manifest"],
                         "b6732bbd9164b603c7cbb5bf9bcbad7fdb5b96e3113b01ee922a3bbcc8931997")
        self.assertEqual(probe["application"], model["application"])
        self.assertEqual(probe["providers"], [NORTH, SOUTH])
