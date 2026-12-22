"""Check the independent P5 timing and audience rules with synthetic provider clocks."""

import unittest

from quotes import verify_quotes as q


class QuoteOracleTests(unittest.TestCase):
    """Detect sequential dispatch, early or delayed selection and forbidden quote traffic."""

    def setUp(self):
        """Supply overlapping requests, two timely replies and a late cheap offer."""
        self.logs = {name: [(dict(q.INTENT, orderId="id"), start * 10**6, end * 10**6)]
                     for name, start, end in zip(q.ACCOUNTS, (0, 10, 20), (160, 240, 1800))}

    def test_cutoff(self):
        """Late quotes may neither win nor hold the order open past the shared window."""
        q.check_round("late", "id", self.logs, 650_000_000)
        for instant in (100, 300, 1800):
            with self.subTest(instant=instant), self.assertRaises(q.v1.WrongObservation):
                q.check_round("late", "id", self.logs, instant * 10**6)

    def test_sequential(self):
        """A correct price alone cannot satisfy the concurrent request requirement."""
        self.logs[q.WEST] = [(dict(q.INTENT, orderId="id"), 300_000_000, None)]
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("late", "id", self.logs, 650_000_000)

    def test_excluded_and_private(self):
        """A provider missing a capability cannot receive even a quote request."""
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("eligible", "id", self.logs, 650_000_000)
        self.logs[q.WEST] = []
        self.logs[q.NORTH][0][0]["customerId"] = "private"
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("eligible", "id", self.logs, 650_000_000)


class QuoteEvidenceTests(unittest.TestCase):
    """Bind P5 decisions, offline probes and inherited checks to the same qualified trees."""

    def checked(self, path):
        """Fail on any change to a recorded input, including the grader and predecessor."""
        report = q.p1.read_json(q.HERE / path)
        for name, digest in report["inputs"].items():
            self.assertEqual(q.p1.sha(q.HERE / name), digest, name)
        return report

    def test_all_three_references(self):
        """Require the exact price control, expected winners, audience, recovery and preserved behavior."""
        for arm in ("conventional", "cohesive", "alchemy"):
            with self.subTest(arm=arm):
                report = self.checked(arm + "-results.json")
                source = "durable/results.json" if arm == "cohesive" else arm + "-results.json"
                previous = q.p1.read_json(q.p4.HERE / source)
                self.assertEqual(report["arm"], arm)
                self.assertEqual(report["parent"], previous["application"])
                self.assertNotEqual(report["application"], report["parent"])
                self.assertEqual(report["handoff"], previous["handoff"])
                self.assertEqual(report["control"], dict(
                    kind="behavioral", assertion="price/wrong-provider", expected=2, observed=3))
                self.assertEqual(report["quotes"], dict(
                    kind="passed", orders=9, winners={case: winner for case, (_, winner) in q.CASES.items()},
                    quotes={"North": 9, "South": 9, "West": 7}, restartedAt="South", releasedAt="South"))
                self.assertEqual(report["offline"]["kind"], "passed")
                self.assertEqual(report["offline"]["originalAttemptsAfterRestart"], 0)
                self.assertEqual(set(report["offline"]["alternateRecovery"]), {"GET"})
                self.assertEqual(report["fallback"], previous["fallback"])
                for stage in ("capabilities", "preferences"):
                    self.assertEqual(report[stage]["kind"], "passed")
                    self.assertEqual(report[stage]["commitments"], previous[stage]["commitments"])
                recovery = report["compensation"]
                self.assertEqual(recovery["kind"], "passed")
                self.assertEqual(recovery["p1"]["kind"], "passed")
                self.assertEqual(recovery["lostReplies"], ["reserve", "release"])
                self.assertEqual(sum(recovery["races"].values()), q.race.ROUNDS)

    def test_quoted_effects_and_schedules(self):
        """Keep model evidence separate from live grades and require the negative witness."""
        report = self.checked("cohesive-results.json")
        inspection = self.checked("inspection.json")
        self.assertEqual(report["sdk"]["revision"], "d96218bb75dccef2bf1fa3f3a078fd07235b2208")
        self.assertEqual(report["sdk"]["manifest"], "e78d77794f544977289acbaa7251bb0547059bf0ab50cf3ce12a65203b2622c2")
        self.assertEqual(inspection["sdk"], report["sdk"]["revision"])
        self.assertEqual(inspection["application"], report["application"])
        self.assertEqual(inspection["providers"], list(q.ACCOUNTS))
        self.assertEqual(inspection["model"], dict(schedules=18, lookupsPerSchedule=3, detected="premature lookup"))
