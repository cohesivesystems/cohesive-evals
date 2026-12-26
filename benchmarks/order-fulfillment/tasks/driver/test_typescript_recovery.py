"""Protect crash grading against unintended resubmission and misleading hook markers."""
import sys
import unittest
from unittest.mock import Mock, patch

from author_typescript import ROOT

sys.path.insert(0, str(ROOT / "durability/typescript"))
import recovery


class RecoveryTests(unittest.TestCase):
    """Exercise failure paths independently of any candidate implementation."""

    def test_lost_acknowledged_identity(self):
        """A missing result must fail before any replay can restart the workflow."""
        client = Mock()
        saved = dict(operationId="x", resultUrl="/fulfillment/results/x")
        with patch.object(recovery, "result", return_value=(404, None)) as poll:
            with self.assertRaisesRegex(AssertionError, "original completion"):
                recovery.verify_completion(client, "db", {}, saved, dict(point="after-submit"))
            poll.assert_called_once_with(client.host, saved["resultUrl"])
            client.post.assert_not_called()

    def test_receipt_on_retry(self):
        """Only ambiguous admission should need another POST before the first result poll."""
        client = Mock()
        client.post.return_value = (202, dict(operationId="x", resultUrl="/fulfillment/results/x"))
        with patch.object(recovery, "result", return_value=(202, None)):
            with self.assertRaisesRegex(AssertionError, "original completion"):
                recovery.verify_completion(client, "db", {}, None, dict(point="before-admission-commit"))
            client.post.assert_called_once_with({})

    def test_repeated_admission_requires_fresh_marker(self):
        """A previous worker's marker must not witness another admission on the same host."""
        with patch.object(recovery, "exercise") as exercise, patch.object(
                recovery, "serve") as serve, patch.object(recovery, "barrier") as barrier:
            for _ in range(2):
                recovery.scenario("host", "db", dict(point="after-admission-commit"))
                callbacks = exercise.call_args.kwargs
                callbacks["start"](True)
                callbacks["observe"]()
                marker = barrier.call_args.args[3]
                self.assertIn("EVAL_CRASH_MARKER=" + marker, serve.call_args.kwargs["runtime"].program)
            first, second = barrier.call_args_list
            self.assertNotEqual(first.args[3], second.args[3])

    def test_marker_without_debit(self):
        """A submitted marker cannot stand in for a committed stock debit."""
        state = dict(status="Submitted", available=5, rows=[])
        with patch.object(recovery, "command", return_value=Mock(returncode=0)), patch.object(
                recovery, "ledger", return_value=state):
            with self.assertRaisesRegex(AssertionError, "committed facts"):
                recovery.barrier("host", "db", "after-submit", "marker", {})

    def test_wrong_receipt(self):
        """Reject substituted result URLs before any GET."""
        with self.assertRaisesRegex(AssertionError, "valid receipt"):
            recovery.receipt((202, dict(operationId="x", resultUrl="/fulfillment/results/y")))


class ArchiveTests(unittest.TestCase):
    """Verify author metering, starting snapshots and independent evidence coverage."""

    def test_durable_pilot(self):
        """Check the three archived dispatches and reapply every participant patch."""
        import shutil
        import tempfile
        from pathlib import Path
        from author_typescript import ARMS, CALIBRATION, Meter, read_json, seed_for, sha, token_updates
        from continue_typescript import restore_patch

        pilot = ROOT / "durability/typescript"
        prompt = CALIBRATION.prompt((pilot / "task.md").read_text())
        packets = set()
        for arm in ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                folder = pilot / "gpt-01" / arm
                dispatch = read_json(folder / "dispatch.json")
                self.assertTrue(dispatch["packet"].startswith(prompt))
                self.assertEqual(dispatch["arm"], arm)
                self.assertEqual(dispatch["databaseSha256"], seed_for("conventional")[1])
                self.assertEqual(dispatch["tokens"], CALIBRATION.limit)
                packets.add(tuple(dispatch[key] for key in ("packet", "controller", "model",
                                  "execServerSha256", "tokenPolicy", "seconds")))
                work = Path(tmp) / "work"
                shutil.copytree(ROOT / "conditions" / arm, work,
                                ignore=shutil.ignore_patterns("node_modules", "dist"))
                restore_patch(work, folder)
                self.assertEqual(sha(folder / "database.dump"), read_json(folder / "checkpoint.json")["databaseSha256"])
                meter = Meter(CALIBRATION)
                for update in token_updates(folder / "events.jsonl.gz"):
                    meter.update(*update)
                session = read_json(folder / "session.json")
                self.assertEqual(meter.summary(), session["budget"])
                self.assertEqual(meter.usage, session["usage"])
                grade = read_json(folder / "grade.json")
                self.assertEqual([case["point"] for case in grade["cases"]], [*recovery.protocol.POINTS, "capacity"])
                self.assertEqual(grade["kind"] == "passed", all(case["kind"] == "passed" for case in grade["cases"]))
        self.assertEqual(len(packets), 1)

    def test_external_barrier(self):
        """Bind hook-free observations to the exact submissions and verify net recovery."""
        from author_typescript import ARMS, read_json, sha

        pilot = ROOT / "durability/typescript"
        expected = [200, dict(status="Submitted", outcome="ReservedAndSubmitted")]
        for arm in ARMS:
            with self.subTest(arm=arm):
                observed = read_json(pilot / "evidence/replay" / f"{arm}.json")
                baseline = read_json(pilot / "evidence/baseline" / f"{arm}.json")
                self.assertEqual(observed["patchSha256"], sha(pilot / "gpt-01" / arm / "submission.patch"))
                self.assertEqual(observed["beforeKill"], baseline["beforeKill"])
                self.assertEqual(observed["beforeKill"], dict(status="Submitted", available=2, reservations=0))
                self.assertEqual(observed["afterRestart"], dict(status="Submitted", available=2, reservations=1))
                self.assertEqual(observed["controlAfterRestart"], expected)
                self.assertEqual(observed["originalResult"], expected)
