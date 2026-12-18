"""Protect the common approval checkpoint and distinguish provider outages from graded source."""
import csv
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


FROZEN = {
    "323-cli": PARENT / "cohesive",
    "323-mcp": PARENT / "cohesive-mcp",
    "326-gpt": PANEL / "gpt",
    "326-claude": PANEL / "claude",
}
PRODUCTION = {"API", "Actor", "Grant", "Domain", "Atomic", "Storage", "Delivery"}


class ApprovalRubricV2(unittest.TestCase):
    """Check manual rubric decisions against frozen evidence without inferring intent from symbols."""

    def setUp(self):
        """Reject duplicate assessments before indexing by submission and responsibility."""
        self.reviews = {name: {} for name in FROZEN}
        with (PANEL / "assessment-v2.csv").open(newline="") as source:
            for row in csv.DictReader(source):
                self.assertNotIn(None, row)
                entries = self.reviews[row["submission"]]
                key = row["responsibility"]
                self.assertNotIn(key, entries)
                entries[key] = row

    def test_evidence(self):
        """Every assessment cites real lines of the original patch, including both separate audits."""
        for name, folder in FROZEN.items():
            with self.subTest(submission=name):
                patch = folder / "submission.patch"
                self.assertEqual(sha(patch), read_json(folder / "public.json")["replaySha256"])
                lines = patch.read_text().splitlines()
                self.assertEqual(PRODUCTION | {"Tests", "Migration"}, set(self.reviews[name]))
                for row in self.reviews[name].values():
                    self.assertIn(row["delegation"], {"native", "mixed", "custom", "missing", "unavailable"})
                    self.assertIn(row["execution"], {"verified", "startup", "blocked", "failed", "untested"})
                    self.assertTrue(row["reason"].strip())
                    self.assertTrue(row["patch_lines"].strip())
                    for span in row["patch_lines"].split():
                        first, _, last = span.partition("-")
                        self.assertTrue(1 <= int(first) <= int(last or first) <= len(lines), span)

    def test_production_counts(self):
        """Blocked paths retain their authored classification and never earn verified credit."""
        for name, folder in FROZEN.items():
            with self.subTest(submission=name):
                entries = self.reviews[name]
                available = {k for k in PRODUCTION if entries[k]["delegation"] != "unavailable"}
                native = {k for k in available if entries[k]["delegation"] == "native"}
                verified = {k for k in available if entries[k]["execution"] == "verified"}
                checks = read_json(folder / "checks.json")
                self.assertEqual(PRODUCTION, available)
                self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
                results = {value["kind"] for value in checks["scenarios"].values()}
                if name == "326-claude":
                    self.assertEqual({"setup"}, results)
                    self.assertIn("Duplicate delivery receipt", checks["registration"])
                    self.assertEqual({"API", "Storage"}, available - native)
                    self.assertEqual({"mixed"}, {entries[k]["delegation"] for k in available - native})
                    self.assertEqual("startup", entries["Delivery"]["execution"])
                    self.assertEqual({"blocked"}, {entries[k]["execution"] for k in available - {"Delivery"}})
                    self.assertFalse(native & verified)
                else:
                    self.assertEqual({"passed"}, results)
                    self.assertEqual(PRODUCTION, native & verified)

    def test_separate_audits(self):
        """Keep migrations and new test execution outside production and exclude inherited-only passes."""
        for name, folder in FROZEN.items():
            with self.subTest(submission=name):
                rows = self.reviews[name]
                self.assertEqual("custom", rows["Migration"]["delegation"])
                checks = read_json(folder / "checks.json")
                migration = "verified" if checks["scenarios"]["repeat_incident"]["kind"] == "passed" else "blocked"
                self.assertEqual(migration, rows["Migration"]["execution"])
                tests = rows["Tests"]
                self.assertEqual("native" if name.startswith("323-") else "custom", tests["delegation"])
                suite = "offline" if tests["delegation"] == "native" else "supervised"
                result = checks["authorTests"][suite]
                self.assertEqual({"passed": "verified", "failed": "failed", "setup": "blocked"}[result],
                                 tests["execution"])
