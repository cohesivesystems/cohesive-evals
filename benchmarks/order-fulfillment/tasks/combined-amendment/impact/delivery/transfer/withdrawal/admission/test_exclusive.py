"""Verify source ancestry and replay the frozen C3–C7 assertions over the SDK evidence."""

import unittest

from replay_exclusive import HERE, REPLAY, c2, read_json, sha
import test_admission_evidence as original


class ExclusiveAdmissionEvidenceTests(unittest.TestCase):
    """Treat the new SDK replay as a separate reference result."""

    @classmethod
    def setUpClass(cls):
        """Load one replay and the original order identities for the independent checks."""
        cls.grade = read_json(REPLAY / "result.json")
        cls.data = {"references": {"cohesive": cls.grade}}
        cls.orders = read_json(c2.HERE.parent / "results.json")["references"]

    def test_provenance(self):
        """Check the frozen schedules, package source, C6 parent and unmodified C7 reference."""
        frozen = read_json(HERE / "results.json")
        for name, digest in frozen["inputs"].items():
            self.assertEqual(sha(HERE / name), digest, name)
        reference = frozen["references"]["cohesive"]
        self.assertEqual(self.grade["parent"], reference["parent"])
        self.assertNotEqual(self.grade["source"], reference["source"])
        self.assertEqual(self.grade["arm"], "cohesive")
        self.assertEqual(self.grade["kind"], "passed")
        self.assertEqual(self.grade["applicationPatch"], sha(REPLAY / "cohesive.patch"))
        manifest = read_json(REPLAY / "dependency-manifest.json")
        self.assertEqual(self.grade["sdk"], manifest["sourceRevision"])
        self.assertEqual(manifest["packageVersion"], "0.1.0-eval." + self.grade["sdk"][:8])
        self.assertEqual(self.grade["manifest"], sha(REPLAY / "dependency-manifest.json"))
        self.assertEqual(self.grade["manifest"], (REPLAY / "sdk.sha256").read_text().strip())
        self.assertEqual(self.grade["previews"], {"9": 10, "10": 9})

    def test_admissions(self):
        """Require two witnessed pre-insert pauses per schedule and reconcile both ledgers."""
        original.AdmissionEvidenceTests.test_admission(self)

    def test_inherited(self):
        """Run the existing withdrawal, transfer and customer assertions unchanged."""
        original.AdmissionEvidenceTests.test_inherited(self)
