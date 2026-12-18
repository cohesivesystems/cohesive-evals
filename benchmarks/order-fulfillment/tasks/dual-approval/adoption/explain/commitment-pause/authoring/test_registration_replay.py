"""Check reported diagnostics against the frozen #355 trees and independent migration observations."""
from unittest import TestCase

from cohesive_evals.evidence import read_json
from registration_replay import DATA, ORIGINAL, PREPARE, RESULTS, SDK, checked


class RegistrationReplayTests(TestCase):
    """Verify the original provenance, failure phase, expected codes and clean control."""

    def setUp(self):
        """Load the retained reports without starting any services."""
        self.records = {path.stem: read_json(path) for path in (DATA / "evidence").glob("*.json")}

    def test_frozen_inputs_and_export(self):
        """Bind every result to its original tree and require export to honor the CLI verdict."""
        rows = read_json(checked(ORIGINAL / "results.json", RESULTS))
        self.assertEqual(set(self.records), {row["slot"] for row in rows})
        for row in rows:
            slot = row["slot"]
            record = self.records[slot]
            self.assertEqual(record["tree"], row["tree"])
            self.assertEqual(record["revision"], SDK["revision"])
            report = record["offline"]
            expected_exit = 0 if slot in PREPARE else 1
            self.assertEqual(report["cli"]["build"], "passed")
            self.assertEqual(report["cli"]["exit"], expected_exit)
            self.assertEqual(report["exportExit"], expected_exit)
            self.assertEqual(report["refreshed"], expected_exit == 0)
            self.assertEqual("validation" in record, slot in PREPARE)

    def test_registration_precedes_binding(self):
        """An invalid success map stops registration with a concrete operation and both alternatives."""
        failure, = self.records["2-cli"]["offline"]["cli"]["checks"]
        self.assertEqual((failure["name"], failure["status"], failure["code"]),
                         ("registration", "failed", "services.subjectSuccessConflict"))
        for text in ("pause-commitments", "Accepted", "202", "NoContent", "204"):
            self.assertIn(text, failure["message"])

    def test_key_and_refusal_are_separate(self):
        """The shared storage error must not suppress the approval process diagnostic."""
        approval, commitments, payment = self.records["1-source"]["offline"]["cli"]["checks"]
        self.assertEqual(approval["code"], "processes.unreachableRejection")
        self.assertIn("partner/approve-recovery", approval["message"])
        for failure in (commitments, payment):
            self.assertEqual(failure["code"], "postgres.mapping.unboundKey")
            self.assertIn("cohesive_partner_commitment_policies", failure["message"])
            self.assertIn("'id'", failure["message"])
            self.assertIn("Id", failure["message"])

    def test_read_only_preparation_and_real_migration(self):
        """Prepare must leave the table absent. Only the working migration creates it on replay."""
        for slot, expected_exit in (("1-cli", 1), ("2-source", 0)):
            row = self.records[slot]
            result = row["validation"]
            self.assertFalse(result["tableBefore"])
            self.assertFalse(result["tableAfterPrepare"])
            self.assertEqual(result["cli"]["exit"], expected_exit)
            *services, probe = result["cli"]["checks"]
            self.assertEqual(services, row["offline"]["cli"]["checks"])
            self.assertEqual([s["status"] for s in services], ["passed"] * 3)
            self.assertEqual(probe["name"], "delivery-schema")
            if slot == "1-cli":
                self.assertEqual(probe["code"], "postgres.migration.42601")
                self.assertEqual(probe["status"], "failed")
                self.assertEqual(result["migrations"], ["42601"])
                self.assertFalse(result["tableAfterMigration"])
            else:
                self.assertEqual(probe["status"], "passed")
                self.assertEqual(result["migrations"], ["passed", "passed"])
                self.assertTrue(result["tableAfterMigration"])
