"""Check v1 source pins, provider isolation and P1 reference grades without network calls."""

import unittest

from qualify_routing import HERE, NORTH, SOUTH, TASKS, check_attempts, read_json, sha, v1


class AttemptTests(unittest.TestCase):
    """Detect mistakes that can leave the final reservation counts unchanged."""

    def setUp(self):
        """Give each provider a different request under an independent identity."""
        self.records = {NORTH: [["north-key"]], SOUTH: [["south-key"]]}
        self.calls = {NORTH: [["GET", "north-key"]], SOUTH: [["POST", "south-key"]]}

    def test_replay_is_allowed(self):
        """An additional attempt under the original key does not imply another commitment."""
        self.calls[NORTH].append(["POST", "north-key"])
        check_attempts("test", self.records, self.calls)

    def test_wrong_lookup_without_commit(self):
        """A cross-provider lookup is observable even when the caller eventually uses the right store."""
        self.calls[SOUTH].append(["GET", "north-key"])
        with self.assertRaises(v1.WrongObservation) as failure:
            check_attempts("test", self.records, self.calls)
        self.assertEqual(failure.exception.assertion, "test/unexpected-attempt/South")
        self.assertEqual(failure.exception.result["observed"], ["GET"])

    def test_new_key_is_not_a_replay(self):
        """An unknown submission must be visible even if the provider refuses it."""
        self.calls[NORTH].append(["POST", "rotated"])
        with self.assertRaises(v1.WrongObservation):
            check_attempts("test", self.records, self.calls)


class EvidenceTests(unittest.TestCase):
    """Check each archived run against the independent warehouse and failure schedule."""

    def test_references_and_controls(self):
        """Require the two original receipts, all three new destinations and the precise negative results."""
        for arm in ("conventional", "cohesive"):
            with self.subTest(arm=arm):
                report = read_json(HERE / f"{arm}-results.json")
                self.assertEqual(arm, report["arm"])
                archive = TASKS / "payment/evidence" / arm
                self.assertEqual(sha(archive / "checkpoint.json"), report["handoff"]["checkpoint"])
                self.assertEqual(sha(archive / "search.tar.gz"), report["handoff"]["search"])
                for name, digest in report["inputs"].items():
                    self.assertEqual(sha(HERE / name), digest, name)
                self.assert_schedule(report["cases"])

    def assert_schedule(self, cases):
        """Apply the same positive schedule and named control expectations across all stacks."""
        reference = cases["reference"]
        self.assertEqual(reference["kind"], "passed")
        self.assertEqual(reference["recovered"], ["North", "South"])
        self.assertEqual(reference["newOrders"], ["South", "North", "South"])
        self.assertEqual(reference["commitments"], {"North": 3, "South": 2})
        self.assertEqual(reference["retainedReviews"], 3)
        for provider, minimum in (("North", 1), ("South", 2)):
            self.assertGreaterEqual(reference["attempts"][provider]["POST"], minimum)
        for fault, label in (("reroute", "inherited/unexpected-attempt/South"),
                             ("sticky", "first-new/wrong-provider")):
            failed = cases[fault]
            self.assertEqual((failed["kind"], failed["assertion"]), ("behavioral", label))
            self.assertNotEqual(failed["expected"], failed["observed"])

    def test_pinned_provider_replay(self):
        """Check the new candidate against the exact old inputs and the original failure labels."""
        folder = HERE / "replay"
        replay = read_json(folder / "results.json")
        baseline = read_json(HERE / "cohesive-results.json")
        self.assertEqual(baseline["handoff"], replay["handoff"])
        self.assertEqual(replay["sdk"], "62d776dbf469a7349aa872ee3b6854b8074bfd1c")
        self.assertEqual(replay["manifest"], "36c097f077179cdd86f5edae8316b39d46e85b4d6daa57775052ae4dffde8f09")
        for name, digest in replay["inputs"].items():
            self.assertEqual(sha(folder / name), digest, name)
        self.assertEqual(replay["application"]["PartnerReservations.cs"], sha(folder / "PartnerReservations.cs"))
        self.assertNotIn("PartnerReservationStore.cs", replay["application"])
        cases = replay["cases"]
        reference = cases["reference"]
        for key in ("kind", "recovered", "newOrders", "commitments", "retainedReviews"):
            self.assertEqual(baseline["cases"]["reference"][key], reference[key], key)
        for provider, submissions in (("North", 1), ("South", 2)):
            self.assertGreaterEqual(reference["attempts"][provider]["POST"], submissions)
            self.assertGreaterEqual(reference["attempts"][provider]["GET"], 1)
        for fault in ("reroute", "sticky"):
            self.assertEqual(cases[fault]["kind"], "behavioral")
            self.assertEqual(cases[fault]["assertion"], baseline["cases"][fault]["assertion"])
            self.assertNotEqual(cases[fault]["expected"], cases[fault]["observed"])

    def test_alchemy_evolution(self):
        """Verify the real predecessor, immutable inputs and matching external grades for native Domain."""
        folder = HERE / "alchemy"
        report = read_json(folder / "results.json")
        self.assertEqual(report["arm"], "alchemy-native")
        self.assertEqual(report["moves"]["kind"], "passed")
        self.assertEqual(len(report["moves"]["items"]), 3)
        self.assertEqual(report["single"], dict(kind="passed", providerReservations=1, revision=1,
                                                retainedReviews=3, restarts=2))
        for name, digest in report["inputs"].items():
            self.assertEqual(sha(folder / name), digest, name)
        self.assertEqual(report["lock"], report["application"]["package-lock.json"])
        self.assertEqual(report["application"]["tests/partner.test.js"], sha(folder / "partner.test.js"))
        self.assertEqual(report["wire"], read_json(TASKS / "partner-reservation/evidence/conventional/wire-fuzz.json"))
        self.assert_schedule(report["cases"])

    def test_atomic_admission(self):
        """Pin the service replay to the original unresolved order and check both broken routes."""
        folder = HERE / "atomic"
        report = read_json(folder / "results.json")
        replay = read_json(HERE / "replay/results.json")
        for name in ("sdk", "handoff"):
            self.assertEqual(replay[name], report[name])
        for name, digest in report["inputs"].items():
            self.assertEqual(sha(folder / name), digest, name)
        self.assertEqual(report["application"]["Admission.cs"], sha(folder / "Admission.cs"))
        self.assert_schedule(report["cases"])
