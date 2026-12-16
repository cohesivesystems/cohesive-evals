"""Protect the common approval checkpoint and distinguish provider outages from graded source."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from verify_approval import NEW, SCENARIOS


HERE = Path(__file__).resolve().parent
PANEL = HERE / "adoption"
PARENT = HERE / "participant-grants/compact/timing-trial"


class ApprovalAdoption(unittest.TestCase):
    """Reconcile the public records without calling any model or inferring SDK use from text."""

    def test_shared_input(self):
        """Require the earlier CLI starter and command-line tools for every dispatch."""
        shared = read_json(PANEL / "pins/common.json")
        cli = read_json(PARENT / "pins/cohesive.json")
        self.assertEqual(cli["dispatchSha256"]["cohesive"], shared["parent"])
        self.assertEqual(read_json(PARENT / "pins/sources.json")["cohesive"], shared["sources"])
        self.assertEqual(read_json(PARENT.parent / "timing-trial.json")["revision"], shared["sdk"])
        self.assertEqual((60000, 2700, "positive-growth-plus-output"),
                         (shared["tokens"], shared["seconds"], shared["tokenPolicy"]))
        for name in ("gpt", "claude", "neon"):
            with self.subTest(model=name):
                pin = read_json(PANEL / "pins" / f"{name}.json")
                self.assertEqual(cli["discoveryCliSha256"], pin["discoveryCliSha256"])
                self.assertNotIn("tools", pin)

    def test_provider_outage(self):
        """The denied Neon request has no score, patch or usage estimate."""
        folder = PANEL / "neon"
        self.assertEqual({"kind": "provider", "code": 402, "updates": 0}, read_json(folder / "failure.json"))
        for name in ("public.json", "submission.patch", "checks.json"):
            self.assertFalse((folder / name).exists())

    def test_frozen_entries(self):
        """Bind both fresh patches to sealed sessions and require the complete independent panel."""
        for name in ("gpt", "claude"):
            with self.subTest(model=name):
                folder = PANEL / name
                pin = read_json(PANEL / "pins" / f"{name}.json")
                report = read_json(folder / "public.json")
                self.assertEqual(pin["dispatchSha256"]["cohesive"], report["hashes"]["dispatch.json"])
                self.assertNotEqual(read_json(PARENT / "cohesive/public.json")["hashes"]["events.jsonl.gz"],
                                    report["hashes"]["events.jsonl.gz"])
                self.assertEqual(sha(folder / "submission.patch"), report["replaySha256"])
                self.assertEqual({}, report["calls"])
                charge = report["growth"] + report["usage"]["outputTokens"]
                self.assertEqual(charge, report["budget"]["charged"])
                self.assertEqual(max(0, charge - 60000), report["budget"]["overrun"])
                checks = read_json(folder / "checks.json")
                self.assertEqual(report["submittedTree"], checks["tree"])
                self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
                self.assertEqual({"offline", "membership", "supervised"}, set(checks["authorTests"]))

    def test_diagnostic_lineage(self):
        """Keep two manual interventions outside the original grade, in their applied order."""
        folder = PANEL / "claude"
        original = read_json(folder / "checks.json")
        self.assertEqual({"setup"}, {row["kind"] for row in original["scenarios"].values()})
        parent = original["tree"]
        for name in ("separate-key", "mapped"):
            diagnostic = read_json(folder / f"{name}.json")
            self.assertEqual(parent, diagnostic["parent"])
            self.assertEqual(sha(folder / f"{name}.patch"), diagnostic["patchSha256"])
            self.assertNotEqual(parent, diagnostic["tree"])
            self.assertEqual(set(NEW), set(diagnostic["scenarios"]))
            parent = diagnostic["tree"]

    def test_fixture_repair(self):
        """A corrected test fixture cannot replace the failing approval test in the frozen record."""
        folder = PANEL / "gpt"
        original = read_json(folder / "checks.json")
        repaired = read_json(folder / "restore.json")
        self.assertEqual("failed", original["authorTests"]["supervised"])
        self.assertEqual(original["tree"], repaired["parent"])
        self.assertEqual(sha(folder / "restore.patch"), repaired["patchSha256"])
        self.assertEqual("passed", repaired["supervised"])
