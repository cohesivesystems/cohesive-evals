"""Check the public pilot evidence and the verifier's failure classifications without an author or Docker."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from dispatch import settings
from submission import publish_source
from verify_membership import SCENARIOS, WrongObservation, evaluate

HERE = Path(__file__).resolve().parent


class MembershipTests(unittest.TestCase):
    """Keep authorization outcomes separate from race barriers, test setup and source provenance."""

    def test_repeat_cannot_replace_existing_observation(self):
        """An export targeting an earlier result must leave the original source and metadata intact."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            arm = "cohesive-mcp"
            frozen = root / "frozen" / arm
            frozen.mkdir(parents=True)
            patch = frozen / "submission.patch"
            patch.write_text("repeat")
            dump(frozen / "public.json", {"hashes": {"submission.patch": sha(patch)}})
            original = root / "earlier"
            original.mkdir()
            (original / "submission.patch").write_text("original")
            before = tool_digest(original)
            with self.assertRaises(FileExistsError):
                publish_source(root, arm, original)
            self.assertEqual(before, tool_digest(original))

    def test_mcp_exporter_drift_stops_dispatch(self):
        """Reject an unsealed or changed development project before the MCP author starts."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "template/Development"
            project.mkdir(parents=True)
            program = project / "Program.cs"
            program.write_text("original")
            pin = root / "pins.json"
            checkpoint = root / "stage/evidence/cohesive-mcp/checkpoint.json"
            checkpoint.parent.mkdir(parents=True)
            dump(checkpoint, dict(authorImage="test"))
            args = (root, "cohesive-mcp", root / "binary", root / "output", pin)
            dump(pin, {})
            with self.assertRaisesRegex(ValueError, "offline exporter"):
                settings(*args)
            dump(pin, dict(exporterSha256=tool_digest(project)))
            self.assertEqual(root / "template", settings(*args)["template"])
            program.write_text("changed")
            with self.assertRaisesRegex(ValueError, "offline exporter"):
                settings(*args)

    def test_missing_barrier_cannot_prove_denial(self):
        """Do not award credit for an ordering that could not be observed."""
        for label in ("database-lock-admission", "pending.revocation"):
            run = Mock(side_effect=WrongObservation(label, "blocked", None))
            self.assertEqual(evaluate(run, "removal"), dict(kind="unsupported", barrier=label))
        self.assertEqual("setup", evaluate(Mock(side_effect=OSError()), "removal")["kind"])

    def test_stale_grants_are_behavioral_failures(self):
        """A real forbidden admission or disclosure must stay a named behavioral failure."""
        controls = read_json(HERE / "results/stale.json")
        for name, result in controls.items():
            error = WrongObservation(result["assertion"], result["expected"], result["observed"])
            self.assertEqual(result, evaluate(Mock(side_effect=error), name))
            self.assertEqual(403, result["expected"][0])
            self.assertEqual(200 if name == "read_race" else 202, result["observed"][0])

    def test_recorded_submissions(self):
        """Verify retained dispatch and source hashes, token accounting and complete case coverage."""
        for name in ("conventional", "cohesive", "cohesive-mcp", "exporter/fresh"):
            with self.subTest(session=name):
                arm = "cohesive-mcp" if name == "exporter/fresh" else name
                folder = HERE / "results" / name
                report = read_json(folder / "public.json")
                pins = read_json(HERE / "pins" / (arm + ".json"))
                self.assertEqual(pins["dispatchSha256"][arm], report["hashes"]["dispatch.json"])
                self.assertEqual(sha(folder / "submission.patch"), report["replaySha256"])
                charged = report["growth"] + report["usage"]["outputTokens"]
                self.assertEqual(charged, report["budget"]["charged"])
                self.assertEqual(max(0, charged - 60_000), report["budget"]["overrun"])
                checks = read_json(folder / "checks.json")
                self.assertEqual("passed", checks["submittedTests"])
                self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
                for scenario in checks["scenarios"].values():
                    self.assertEqual("passed", scenario["kind"])
                self.assertEqual(403, checks["scenarios"]["read_race"]["subsequent"])

    def test_exporter_repeat_matches_dispatch_and_trace_evidence(self):
        """Tie the observed MCP calls and pre-edit charges to each session's private trace digest."""
        fresh = HERE / "results/exporter/fresh"
        comparison = read_json(fresh / "comparison.json")
        control = read_json(fresh.parent / "report.json")
        self.assertEqual(control["exporter"], read_json(fresh / "public.json")["exporterSha256"])
        self.assertEqual(control["services"]["starter"]["operations"], read_json(fresh / "service.json")["operations"])
        for key, path in (("original", HERE / "results/cohesive-mcp"), ("repeat", fresh)):
            report = read_json(path / "public.json")
            row = comparison[key]
            self.assertEqual(report["hashes"]["events.jsonl.gz"], row["traceSha256"])
            self.assertEqual(sum(report["calls"].values()), row["mcpCalls"])
            before = row["usageBeforeEditEvent"]
            self.assertEqual(before["inputGrowth"] + before["output"], before["charged"])
            self.assertEqual(before["charged"] + row["remainingCharge"], report["budget"]["charged"])
