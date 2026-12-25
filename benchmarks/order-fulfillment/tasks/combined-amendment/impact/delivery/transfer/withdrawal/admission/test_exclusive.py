"""Verify source ancestry and replay the frozen C3–C7 assertions over the SDK evidence."""

import unittest

from replay_exclusive import CHANNEL, HERE, REACTION, REPLAY, c2, read_json, sha
import test_admission_evidence as original


class ExclusiveAdmissionEvidenceTests(unittest.TestCase):
    """Treat the new SDK replay as a separate reference result."""

    replay = REPLAY

    @classmethod
    def setUpClass(cls):
        """Load one replay and the original order identities for the independent checks."""
        cls.grade = read_json(cls.replay / "result.json")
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
        self.assertEqual(self.grade["applicationPatch"], sha(self.replay / "cohesive.patch"))
        manifest = read_json(self.replay / "dependency-manifest.json")
        self.assertEqual(self.grade["sdk"], manifest["sourceRevision"])
        self.assertEqual(manifest["packageVersion"], "0.1.0-eval." + self.grade["sdk"][:8])
        self.assertEqual(self.grade["manifest"], sha(self.replay / "dependency-manifest.json"))
        self.assertEqual(self.grade["manifest"], (self.replay / "sdk.sha256").read_text().strip())
        self.assertEqual(self.grade["previews"], {"9": 10, "10": 9})

    def test_admissions(self):
        """Require two witnessed pre-insert pauses per schedule and reconcile both ledgers."""
        original.AdmissionEvidenceTests.test_admission(self)

    def test_inherited(self):
        """Run the existing withdrawal, transfer and customer assertions unchanged."""
        original.AdmissionEvidenceTests.test_inherited(self)


class RoutedReactionEvidenceTests(ExclusiveAdmissionEvidenceTests):
    """Apply every admission and inherited assertion to the declaratively routed replay."""

    replay = REACTION

    def test_separate_replay(self):
        """Ensure the new evidence represents different app and SDK artifacts on the same parent."""
        first = read_json(self.replay / "first-attempt.json")
        self.assertEqual(first["applicationPatch"], self.grade["applicationPatch"])
        self.assertEqual(first["parent"], self.grade["parent"])
        self.assertNotEqual(first["sdk"], self.grade["sdk"])
        previous = read_json(REPLAY / "result.json")
        self.assertEqual(self.grade["parent"], previous["parent"])
        for key in ("sdk", "manifest", "source", "applicationPatch"):
            self.assertNotEqual(self.grade[key], previous[key], key)


class ChannelRoutingEvidenceTests(ExclusiveAdmissionEvidenceTests):
    """Verify the named channel and provider policy replay on the same sealed application."""

    replay = CHANNEL

    def test_same_parent_new_release(self):
        """Keep the preceding reaction reference and pin distinct."""
        previous = read_json(REACTION / "result.json")
        self.assertEqual(self.grade["parent"], previous["parent"])
        for key in ("sdk", "manifest", "source", "applicationPatch"):
            self.assertNotEqual(self.grade[key], previous[key], key)

    def test_event_and_provider_identity_across_replays(self):
        """Compare deliveries independent of recipient order and provider-generated tickets."""
        previous = read_json(REACTION / "result.json")["admissions"]
        for label, current in self.grade["admissions"].items():
            with self.subTest(schedule=label):
                earlier = previous[label]
                self.assertCountEqual(current["notifications"], earlier["notifications"])
                self.assertEqual(self.operations(current), self.operations(earlier))

    @staticmethod
    def operations(run):
        """Select each first provider commit with its key and chosen account label."""
        return [(row["key"], row["body"]["provider"]) for row in run["attempts"] if row.get("fresh")]
