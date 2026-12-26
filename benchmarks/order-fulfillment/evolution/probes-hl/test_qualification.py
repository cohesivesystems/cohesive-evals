"""Exercise failure priority and retained observations without PostgreSQL or a build."""
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import qualify as hl


class BarrierTests(unittest.TestCase):
    """Simulate the psql connection and require bounded cleanup on every exit."""

    def setUp(self):
        """Supply an actual PID pipe but keep process exit and timeouts under test control."""
        self.db = Mock(container="probe")
        self.holder = MagicMock()
        self.holder.__enter__.return_value = self.holder
        self.pid_pipe()
        self.enterContext(patch.object(hl.subprocess, "Popen", return_value=self.holder))
        self.holder.poll.return_value = None

    def pid_pipe(self):
        """Supply a fresh stdin and a complete psql response for one holder."""
        self.holder.stdin = io.BytesIO()
        reader, writer = os.pipe()
        self.holder.stdout = os.fdopen(reader, "rb")
        self.addCleanup(self.holder.stdout.close)
        with os.fdopen(writer, "w") as stream:
            print(123, file=stream)

    def test_nonzero_exit_preserves_mismatch(self):
        """An expired lock holder must not displace the mismatch that ended the probe."""
        self.holder.wait.return_value = 2
        mismatch = hl.Failure("L-06", "pending duplicate", 409, 202)
        with self.assertRaises(hl.Failure) as caught, hl.pending_barrier(self.db, "cohesive"):
            raise mismatch
        self.assertIs(caught.exception, mismatch)
        self.assertIn("barrier", " ".join(mismatch.__notes__))
        self.assertTrue(self.holder.stdin.closed and self.holder.stdout.closed)

    def test_nonzero_exit_alone_is_infrastructure(self):
        """A failed holder exit after an otherwise successful probe blocks qualification."""
        self.holder.wait.return_value = 2
        with self.assertRaisesRegex(RuntimeError, "barrier"), hl.pending_barrier(self.db, "conventional"):
            pass

    def test_partial_pid_does_not_block_or_admit_the_probe(self):
        """A short read must leave the deadline in control until the PID line is complete."""
        reader, writer = os.pipe()
        self.holder.stdout = os.fdopen(reader, "rb")
        self.addCleanup(self.holder.stdout.close)
        self.holder.wait.return_value = 0

        def interrupted(holder, read, label, timeout):
            """Stop between the two chunks without relying on wall time."""
            self.assertIs(holder, self.holder)
            self.assertGreater(timeout, 0)
            self.assertFalse(os.get_blocking(reader))
            self.assertIsNone(read())
            raise TimeoutError(label)

        with os.fdopen(writer, "wb") as stream:
            stream.write(b"12")
            stream.flush()
            with patch("cohesive_evals.campaign.barrier.wait", side_effect=interrupted):
                with self.assertRaisesRegex(TimeoutError, "PID"), hl.pending_barrier(self.db, "cohesive"):
                    self.fail("Partial PID admitted a replay")
        self.assertTrue(self.holder.stdin.closed and self.holder.stdout.closed)

    def test_clean_barrier_binds_the_waiter_to_the_holder(self):
        """The witness must name this backend and lock the matching application's inventory."""
        self.holder.wait.return_value = 0
        with patch.object(hl, "read_facts", return_value=True) as read:
            with hl.pending_barrier(self.db, "cohesive") as confirm:
                self.assertIn(b"LOCK TABLE public.cohesive_inventory", self.holder.stdin.getvalue())
                confirm()
        self.assertIn("123 = ANY(pg_blocking_pids(pid))", read.call_args.args[2])
        self.assertTrue(self.holder.stdin.closed and self.holder.stdout.closed)
        self.holder.kill.assert_not_called()

    def test_timeout_kills_and_reaps_with_a_deadline(self):
        """Never enter the implicit unbounded Popen wait, even during a second failure."""
        for primary in (None, TimeoutError("missing waiter")):
            with self.subTest(primary=primary):
                if primary:
                    self.pid_pipe()
                self.holder.reset_mock()
                self.holder.wait.side_effect = [subprocess.TimeoutExpired("psql", 8), -9]
                with self.assertRaises(type(primary) if primary else subprocess.TimeoutExpired) as caught:
                    with hl.pending_barrier(self.db, "conventional"):
                        if primary:
                            raise primary
                if primary:
                    self.assertIs(caught.exception, primary)
                self.holder.kill.assert_called_once_with()
                self.holder.__exit__.assert_not_called()
                self.assertEqual(self.holder.wait.call_count, 2)
                for call in self.holder.wait.call_args_list:
                    self.assertGreater(call.kwargs["timeout"], 0)

    def test_second_timeout_still_preserves_mismatch(self):
        """Even a timed-out reap must leave the first behavioral result observable."""
        self.holder.wait.side_effect = subprocess.TimeoutExpired("psql", 8)
        mismatch = hl.Failure("L-06", "pending duplicate", 409, 202)
        with self.assertRaises(hl.Failure) as caught, hl.pending_barrier(self.db, "conventional"):
            raise mismatch
        self.assertIs(caught.exception, mismatch)
        self.assertIn("TimeoutExpired", " ".join(mismatch.__notes__))
        self.holder.kill.assert_called_once_with()
        self.assertEqual(self.holder.wait.call_count, 2)
        self.holder.__exit__.assert_not_called()
        self.assertTrue(self.holder.stdout.closed)


class ExerciseTests(unittest.TestCase):
    """Use real driver control flow with only the host and behavioral suites replaced."""

    def setUp(self):
        """Keep each test's private seed and launch records in a disposable directory."""
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(hl, "setup_database", return_value=("app", {})))
        self.enterContext(patch.object(hl, "run_seed"))
        self.enterContext(patch.object(hl, "read_facts"))
        self.enterContext(patch.object(hl.review_storage, "resolve",
                                      side_effect=lambda name, _: hl.review_storage.REFERENCE[name]))
        self.enterContext(patch.object(hl.harness, "start", return_value=(Mock(), "url")))
        self.enterContext(patch.object(hl.harness, "stop"))
        self.probe = self.enterContext(patch.object(hl, "Probe")).return_value
        self.profile = hl.harness.profile("e1")
        self.http = hl.harness.load("base", hl.harness.CASE / "conditions/conventional/tests/contract_tests.py")
        self.http.exercise = Mock()
        self.examples = Mock(SEED={})
        self.invariants = Mock()
        self.invariants.fixture.return_value = {}
        for suite in (self.http, self.examples, self.invariants):
            suite.exercise.return_value = []
        self.enterContext(patch.object(hl.harness, "load", side_effect=[self.http, self.invariants, self.examples]))

    def test_focused_review_reports_pending_replay(self):
        """The focused L run also reaches pending replay, without the full read-limit sweep."""
        report = hl.exercise(None, None, "G0L", "conventional", self.output, False)
        self.probe.pending_replay.assert_called_once()
        self.probe.read_limits.assert_not_called()
        self.assertIs(report["pendingReplay"], True)

    def test_baseline_assertion_is_retention_failure(self):
        """Translate only the running suite's behavioral mismatch into an H-07 failure."""
        self.http.exercise.side_effect = AssertionError("wrong stock")
        with self.assertRaisesRegex(hl.Failure, "H-07.*wrong stock"):
            hl.exercise(None, None, "G0H", "conventional", self.output, True)

    def test_invariants_preserve_explicit_failure(self):
        """Keep named assertions intact even though Failure also subclasses AssertionError."""
        mismatch = hl.Failure("L-07", "inherited marker", True, False)
        self.invariants.exercise.side_effect = mismatch
        with self.assertRaises(hl.Failure) as caught:
            hl.exercise(None, None, "G0L", "cohesive", self.output, True)
        self.assertIs(caught.exception, mismatch)

    def test_infrastructure_is_unscored(self):
        """Transport problems still escape without being reported as invariant failures."""
        self.invariants.exercise.side_effect = RuntimeError("host unavailable")
        with self.assertRaisesRegex(RuntimeError, "host unavailable"):
            hl.exercise(None, None, "G0H", "conventional", self.output, True)

    def test_http_timeout_is_unscored(self):
        """The older client's polling assertion is a deadline, not a retention mismatch."""
        self.http.exercise.side_effect = AssertionError(("poll timeout", "operation"))
        with self.assertRaisesRegex(TimeoutError, "operation"):
            hl.exercise(None, None, "G0H", "conventional", self.output, True)

    def test_server_error_is_unscored(self):
        """Fail before a legacy client could turn a broken host into a response mismatch."""
        client = hl.retained_client(self.http.Client, True)("url")
        with patch.object(self.http.Client, "request", return_value=(503, None)):
            with self.assertRaisesRegex(RuntimeError, "Host error 503"):
                client.request("GET", "/orders/a")

    def test_restart_preserves_original_obligation(self):
        """After restart, a named E failure gets the same retention identity as during run."""
        profile = self.profile
        profile["visible"].exercise = Mock(return_value=[])
        checks = profile["checks"]
        checks.Checks = Mock()
        checks.Checks.return_value.after_restart.side_effect = checks.BehavioralFailure("E1-test", "wrong limit")
        with patch.object(hl.harness, "selected_profiles", return_value=[profile]):
            with self.assertRaisesRegex(hl.Failure, "L-07 E1-test.*wrong limit"):
                hl.exercise(None, None, "G3L", "conventional", self.output, True)
