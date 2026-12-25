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


class ExportEvidenceTests(TestCase):
    """Tie the session claims to the fixed inputs, archived patches and first grades."""

    def test_assignment(self):
        """Hold SDK, access, workload and limits fixed while changing the export wiring."""
        from cohesive_evals.evidence import sha
        from export_trial import FOLDER
        from verify_pause import panel

        pins = read_json(DATA / "pins.json")
        old = read_json(PRIOR / "pins.json")
        for field in ("sdk", "digest", "order", "model", "budget", "seconds", "image",
                      "binary", "controller", "checkpoint"):
            self.assertEqual(pins[field], old[field], field)
        self.assertNotEqual(pins["starter"], old["starter"])
        for name, digest in pins["hashes"].items():
            self.assertEqual(sha(FOLDER / name), digest, name)
        reference = pins["qualification"]["reference"]
        self.assertEqual(set(reference), set(panel(None)))
        self.assertTrue(all(result["kind"] == "passed" for result in reference.values()))
        controls = pins["qualification"]["controls"]
        self.assertEqual(set(controls), set(old["qualification"]["controls"]))
        for name, fault in controls.items():
            for key in ("scenario", "assertion", "expected"):
                self.assertEqual(fault[key], old["qualification"]["controls"][name][key])

    def test_author_evidence(self):
        """Only commands with observed reports count, even if a later offline replay succeeded."""
        from test_repeat import submission_digest

        old = read_json(PRIOR / "results.json")
        rows = read_json(DATA / "results.json")
        evidence = read_json(DATA / "export-evidence.json")
        self.assertEqual(len({r["trace"] for r in old + rows}), 8)
        for before, row in zip(old, rows, strict=True):
            slot = row["slot"]
            record = evidence[slot]
            self.assertEqual((slot, row["reader"]), (before["slot"], before["reader"]))
            self.assertEqual((record["trace"], record["sourceTree"]), (row["trace"], row["tree"]))
            self.assertEqual(submission_digest(DATA, slot), row["patch"], slot)
            self.assertEqual(row["charged"], row["output"] + row["uncached"])
            self.assertEqual(set(row["checks"]), set(before["checks"]))
            self.assertEqual(row["missingOutputs"], len(row["signals"]["missing"]))
            events = record["author"]
            reported = [e["command"] for e in events if "checks" in e]
            self.assertEqual(row["preflight"], [{"command": i, "reports": 1} for i in reported])
            published = any(e.get("published") for e in events)
            self.assertEqual(published, "artifacts/development.json" in row["changed"])
            for event in events:
                if "cli" in event:
                    self.assertIn(event["command"], row["signals"]["cli"])
                    self.assertTrue(row["reader"])
                elif "checks" in event:
                    self.assertEqual(event["published"], all(c["status"] == "passed" for c in event["checks"]))

    def test_rejection_correction(self):
        """Verify the failed and corrected exports on the same submitted approval process."""
        events = read_json(DATA / "export-evidence.json")["2-source"]["author"]
        failure, success = [event for event in events if "checks" in event]
        self.assertEqual((failure["command"], success["command"]), (15, 17))
        self.assertEqual(failure["checks"][0]["code"], "processes.unreachableRejection")
        self.assertFalse(failure["published"])
        self.assertTrue(success["published"])
        self.assertIn("onRejection: TransitionRejection.ReturnOutcome",
                      (DATA / "submissions" / "2-source.patch").read_text())

    def test_first_grades(self):
        """Keep startup failures separate from unobserved behavior and preserve race evidence."""
        for row in read_json(DATA / "results.json"):
            checks = row["checks"]
            if row["slot"] == "2-source":
                self.assertTrue(all(result["kind"] == "passed" for result in checks.values()))
                for operation in ("reserve", "expire", "approve"):
                    self.assertTrue(checks["pause.order." + operation]["overlap"])
            else:
                self.assertEqual(checks["control.authority"]["kind"], "setup")
                for name, result in checks.items():
                    if name != "control.authority":
                        self.assertEqual(result, dict(kind="blocked", prerequisite="control.authority"))
