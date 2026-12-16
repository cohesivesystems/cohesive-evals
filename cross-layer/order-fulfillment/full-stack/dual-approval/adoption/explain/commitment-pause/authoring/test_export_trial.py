"""Check the offline export intervention against the known #353 observations."""
from unittest import TestCase

from export_trial import DATA, PRIOR, SDK
from cohesive_evals.evidence import read_json


class ExportQualificationTests(TestCase):
    """Require the expected diagnostic per case and a snapshot only on successful export."""

    def test_starter(self):
        """Both application services must bind offline through the direct CLI."""
        self.assertEqual(SDK, read_json(PRIOR / "pins.json")["sdk"])
        cli = read_json(DATA / "controls.json")["cli"]
        self.assertEqual(cli["build"], "passed")
        self.assertEqual([(item["name"], item["status"]) for item in cli["checks"]],
                         [("partner", "passed"), ("payment", "passed")])

    def test_replay(self):
        """Disambiguate a failed build, unreachable branch, optional identity and a clean export."""
        results = read_json(DATA / "controls.json")["export"]
        self.assertEqual(results["2-cli"]["build"], "failed")
        self.assertIn("COHPC004", results["2-cli"]["diagnostic"])
        for case in ("1-cli", "2-source", "1-source", "handle", "reservation", "order"):
            with self.subTest(case=case):
                result = results[case]
                self.assertEqual(result["build"], "passed")
                partner, payment = result["checks"]
                self.assertEqual((payment["name"], payment["status"]), ("payment", "passed"))
                self.assertEqual(partner["name"], "partner")
                clean = case in ("reservation", "order")
                self.assertEqual(result["refreshed"], clean)
                self.assertEqual(result["exit"], 0 if clean else 1)
                self.assertEqual(partner["status"], "passed" if clean else "failed")
                if case in ("1-source", "handle"):
                    self.assertIn("expr.result.typeMismatch", partner["message"])
                    self.assertIn("Entity.partition", partner["message"])
                elif not clean:
                    self.assertEqual(partner["code"], "processes.unreachableRejection")
                    self.assertIn("partner/approve-recovery", partner["message"])
