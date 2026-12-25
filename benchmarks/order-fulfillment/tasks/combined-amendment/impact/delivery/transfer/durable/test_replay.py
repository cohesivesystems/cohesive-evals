"""Validate the durable C5 replay against the original independent witnesses and hashes."""

import unittest

import replay
import test_c5_evidence
from transfer_checks import CASES


class DurableReactionTests(unittest.TestCase):
    """Keep the SDK replay separate from the original three application grades."""

    @classmethod
    def setUpClass(cls):
        """Load only sealed artifacts, without starting the provider or a database."""
        cls.data = replay.read_json(replay.REPLAY / "results.json")

    def test_lineage(self):
        """Require the original qualification inputs, C5 parent and complete inherited previews."""
        original = replay.read_json(replay.HERE / "results.json")
        for path, digest in original["inputs"].items():
            self.assertEqual(replay.sha(replay.HERE / path), digest, path)
        self.assertEqual(self.data["manifest"], replay.MANIFEST)
        self.assertEqual(self.data["version"], "0.1.0-eval." + self.data["sdk"][:8])
        for path, digest in self.data["inputs"].items():
            self.assertEqual(replay.sha(replay.REPLAY / path), digest, path)
        previous = original["references"]["cohesive"]
        self.assertEqual(set(self.data["references"]), {"cohesive"})
        grade = self.data["references"]["cohesive"]
        self.assertEqual(grade["kind"], "passed")
        self.assertEqual(grade["parent"], previous["source"])
        self.assertNotEqual(grade["source"], previous["source"])
        self.assertEqual(grade["previews"], previous["previews"])

    def test_ledger(self):
        """Apply the original ticket, provider, status and stock assertions to the replay."""
        test_c5_evidence.TransferEvidenceTests.test_provider_ledger(self)

    def test_notifications(self):
        """Apply the inherited webhook assertions including abort and policy replacement."""
        test_c5_evidence.TransferEvidenceTests.test_customer_delivery(self)

    def test_reconciliation(self):
        """Independently verify lookup of each committed effect after a lost reply."""
        transfers = self.data["references"]["cohesive"]["transfers"]
        for label, case in CASES.items():
            if not case.hold:
                continue
            with self.subTest(label=label):
                rows = transfers[label]["attempts"]
                held = next(i for i, row in enumerate(rows) if row.get("held"))
                key = rows[held]["key"]
                subsequent = [row for row in rows[held + 1:] if row["key"] == key]
                self.assertTrue(any(row["action"] == "lookup" and row["found"] for row in subsequent))
                self.assertFalse(any(row["action"] != "lookup" for row in subsequent))


if __name__ == "__main__":
    unittest.main()
