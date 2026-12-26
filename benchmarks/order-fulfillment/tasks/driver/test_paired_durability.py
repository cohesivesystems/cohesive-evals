"""Check the frozen pair and exercise false-positive controls without Docker or model calls."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase

from cohesive_evals.evidence import dump, read_json, sha
import lean_durability as lean
import paired_report
from matched_durability import DURABLE

REPORT = DURABLE / "lean-rust-paired"


class PairedTests(TestCase):
    """Protect the matched schedules, native evidence and frozen sources."""

    def test_complete_pair(self):
        """Both arms meet the same gates without ranking different valid winner sets."""
        summary = paired_report.compare(REPORT, archived=True)
        self.assertEqual(set(summary), {"lean-rust", "conventional"})
        for arm, grade in summary.items():
            with self.subTest(arm=arm):
                self.assertTrue(grade["passed"])
                self.assertEqual(grade["recovery"]["passed"], 11)
                self.assertEqual(grade["winners"], [6, 2])
                self.assertEqual(grade["native"], "passed")

    def test_live_oracle_rejects_an_unrelated_input(self):
        """The live path must reject a changed digest even when every recorded outcome passes."""
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "lean"
            shutil.copytree(REPORT / "lean-rust", folder)
            run = read_json(folder / "run.json")
            run["oracle"] = paired_report.oracle()
            run["oracle"]["tasks/driver/native_history.py"] = "0" * 64
            dump(folder / "run.json", run)
            with self.assertRaisesRegex(ValueError, "Stale"):
                paired_report.score(folder, "lean-rust")

    def test_recovery_marker_provenance(self):
        """An archived report must use the measured marker, while live runs use isolated markers."""
        name = "durability/typescript/recovery.py"
        source = DURABLE / "typescript/recovery.py"
        live = paired_report.oracle()
        measured = paired_report.measured_oracle()
        self.assertEqual(live[name], sha(source))
        self.assertNotEqual(live[name], measured[name])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "lean"
            shutil.copytree(REPORT / "lean-rust", folder)
            run = read_json(folder / "run.json")
            self.assertEqual(run["oracle"], measured)
            run["oracle"][name] = live[name]
            dump(folder / "run.json", run)
            with self.assertRaisesRegex(ValueError, "Stale"):
                paired_report.score(folder, "lean-rust", archived=True)

    def test_recovery_delta_requires_exact_source(self):
        """Even unrelated edits outside the reverse patch must invalidate its parent."""
        with TemporaryDirectory() as tmp:
            changed = Path(tmp) / "recovery.py"
            changed.write_bytes((DURABLE / "typescript/recovery.py").read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Parent snapshot drift"):
                paired_report.measured_recovery(changed, REPORT / "verifier")

    def test_observed_pair(self):
        """Compare the retained observations, allowing engine-specific IDs and activity lists."""
        for report, excluded in (("grade", {"dotnet", "receipt"}), ("native", {"runs"})):
            normalized = []
            for arm in ("conventional", "lean-rust"):
                cases = read_json(REPORT / arm / f"{report}.json")["cases"]
                rows = cases.items() if report == "native" else enumerate(cases)
                normalized.append({key: {k: v for k, v in row.items() if k not in excluded}
                                   for key, row in rows})
            self.assertEqual(*normalized, report)

    def test_tampered_report(self):
        """Do not combine grades from separate builds or incomplete schedules."""
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "lean"
            shutil.copytree(REPORT / "lean-rust", folder)
            report = read_json(folder / "grade.json")
            report["cases"].pop()
            dump(folder / "grade.json", report)
            with self.assertRaisesRegex(ValueError, "Stale"):
                paired_report.score(folder, "lean-rust", archived=True)

    def test_deployment_identity(self):
        """Reject the host-local deployment even with the correct runtime pin."""
        source = read_json(REPORT / "lean-rust/run.json")["source"]
        hashes = source["build"]["hashes"]
        hashes[lean.MODEL] = hashes["Mixed.cohesive"]
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            paired_report.verify_source("lean-rust", source)

    def test_committed_versions(self):
        """A repeated version or a gap cannot stand for two independent writes."""
        initial = {"_etag": "a", "partitionKey": "local",
                   "value": {"rows": [["stock", {"available": 5}]]}}
        debit = ("a", "b", 2)
        self.assertEqual(lean.changes(initial, [debit, ("b", "c", 5)]), [[5, 2, 1], [2, 5, 2]])
        for entry in [("b", "b", 5), ("x", "c", 5), ("b", "a", 5)]:
            with self.assertRaises(AssertionError):
                lean.changes(initial, [debit, entry])

    def test_observation_without_receipt(self):
        """A journal branch, unrelated owner or changed payload cannot count as an activity."""
        invocation = dict(instance="a", workflow="fulfill", history=[dict(slot=4, passed=True)])
        claim = dict(instance="a", step=4, root="example/inventory", key="stock",
                     operation="reserve", payload={"quantity": 3})
        receipt = dict(root=claim["root"], key="stock", operation="reserve", payload=claim["payload"],
                       decision={"applied": True})
        valid = [("a", 4, receipt)]
        run, = lean.history(invocation, [claim], [], valid)
        self.assertEqual(run["activities"], [dict(id=4, name="reserve", completed=True)])
        for remote in [[], valid * 2, [("b", 4, receipt)], [("a", 4, dict(receipt, payload={}))],
                       [("a", 4, dict(receipt, decision={"applied": False}))]]:
            with self.assertRaises(AssertionError):
                lean.history(invocation, [claim], [], remote)
