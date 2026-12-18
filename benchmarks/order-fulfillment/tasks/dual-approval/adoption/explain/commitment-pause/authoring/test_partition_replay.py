"""Verify replay provenance and independently recorded outcomes without Docker or author calls."""
from unittest import TestCase

from cohesive_evals.evidence import read_json, sha
from partition_replay import DATA, ORDER, ORIGINAL, RESULTS, RUNNABLE, SDK


class PartitionReplayTests(TestCase):
    """Keep inherited diagnostics, author changes and post-session results distinct."""

    def setUp(self):
        """Load the public first grades and separate unscored observations."""
        self.report = read_json(DATA / "report.json")
        self.cases = self.report["cases"]
        self.first = {r["slot"]: r for r in read_json(ORIGINAL / "results.json")}

    def test_frozen_panel(self):
        """Each repaired submission must have all original results plus a distinct second-site check."""
        self.assertEqual(sha(ORIGINAL / "results.json"), RESULTS)
        self.assertEqual(self.report["firstGrades"], RESULTS)
        self.assertEqual(self.report["sdk"], SDK["revision"])
        self.assertEqual(set(self.cases), {"starter", *ORDER})
        for name in RUNNABLE:
            row = self.cases[name]
            self.assertNotEqual(self.first[name]["tree"], row["preflight"]["tree"])
            self.assertIn("delivery-schema", row["preflight"]["checks"])
            self.assertEqual(row["other"]["kind"], "passed")
            self.assertEqual(set(row["panel"]), set(self.first[name]["checks"]))
            self.assertEqual(len(row["panel"]), 27)
            self.assertEqual({r["kind"] for r in row["panel"].values()}, {"passed"})
        self.assertEqual(set(self.cases["2-cli"]), {"raw"})
        self.assertEqual(self.first["2-cli"]["checks"]["control.authority"]["kind"], "setup")

    def test_source_locations(self):
        """A common stock branch is inherited. Only the two CLI patches add reachable returns."""
        for slot in ("starter", *ORDER):
            raw = self.cases[slot]["raw"]
            self.assertEqual(raw["build"], "rejected")
            self.assertIn("COHPC003", raw["codes"])
            locations = [marker["file"] for marker in raw["markers"]]
            expected = ["FulfillmentDomain.cs"]
            if slot.endswith("-cli"):
                expected.extend(["PartnerCommitments.cs", "PartnerRecovery.cs",
                                 "PartnerReservationEndpoints.cs", "PartnerReservationEndpoints.cs"])
            self.assertCountEqual(locations, expected)
            self.assertEqual(len({(m["file"], m["line"]) for m in raw["markers"]}), len(locations))

    def test_preflight_does_not_prove_runtime_initialization(self):
        """A required read without a startup declaration must reproduce the second-site refusal."""
        control = self.report["requiredOnly"]
        fixed = self.cases["1-cli"]["preflight"]
        self.assertEqual(control["checks"], fixed["checks"])
        self.assertNotEqual(control["tree"], fixed["tree"])
        outcome = control["other"]
        self.assertEqual((outcome["kind"], outcome["assertion"]), ("behavioral", "other.pause"))
        self.assertEqual(outcome["expected"], [204, None])
        self.assertEqual(outcome["observed"][0], 422)
        self.assertEqual(outcome["observed"][1]["code"], "services.process.incomplete")
