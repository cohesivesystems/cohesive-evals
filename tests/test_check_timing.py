"""Test actual shell exit capture, trace validation and controller attribution without provider access."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from cohesive_evals.harness import check_timing as timing


class CheckTimingTests(unittest.TestCase):
    """Keep clock evidence separate from outer command text, exit status and output."""

    def test_preserves_launcher(self):
        """Mount a timed copy without touching the participant's submitted file."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            check = root / "check"
            original = timing.HEADER + b"set -eu\nexit 7\n"
            check.write_bytes(original)
            check.chmod(0o755)
            stage = root / "stage"
            args = timing.overlay(check, stage)
            self.assertEqual(original, check.read_bytes())
            self.assertEqual((stage / "check").read_bytes(), timing.HEADER + timing.HOOK + b"set -eu\nexit 7\n")
            self.assertIn(f"{stage.resolve()}/check:/work/check:ro", args)
            self.assertIn(f"{stage.resolve()}/check-clock:/tools/check-clock:ro", args)
            self.assertIn("--tmpfs", args)
            for invalid in (b"#!/bin/bash\ntrue", timing.HEADER + b"trap true EXIT", timing.HEADER + b"exec test"):
                check.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    timing.overlay(check, root / "another")

    @unittest.skipUnless(Path("/proc/uptime").is_file(), "Requires the Linux author environment")
    def test_compound_shell(self):
        """Mask a failure and run a second suite under redirection. Only executed children count."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "check"
            source.write_bytes(timing.HEADER + b"set -eu\necho checked\nexit \"$1\"\n")
            source.chmod(0o755)
            stage = root / "stage"
            timing.overlay(source, stage)
            # Exercise the installed clock with local equivalents of the two container paths.
            script = (stage / "check").read_text().replace("/tools/check-clock", "./check-clock")
            (stage / "check").chmod(0o700)
            (stage / "check-clock").chmod(0o600)
            (stage / "check").write_text(script)
            (stage / "check-clock").write_text(timing.CLOCK.replace("/run/check-clock/events", "events"))
            result = subprocess.run(
                ["sh", "-c", "cat ./check >/dev/null; false && ./check 1; X=1 ./check 9 || :; sh ./check 0 >/dev/null"],
                cwd=stage, capture_output=True, check=True, timeout=10
            )
            self.assertEqual((result.stdout, result.stderr), (b"checked\n", b""))
            trace = (stage / "events").read_bytes()
            if len(subprocess.check_output(["/bin/date", "+%s%3N"]).strip()) != 13:
                # BusyBox date can silently emit whole seconds. Never treat them as milliseconds.
                with self.assertRaisesRegex(ValueError, "Malformed check event"):
                    timing.parse(trace)
                return
            samples = timing.parse(trace)
            self.assertEqual([sample["exitCode"] for sample in samples], [9, 0])

    def test_parallel_and_interrupted(self):
        """Out-of-order exits pair by PID. A missing exit has neither elapsed time nor an exit code."""
        trace = (b"start 11 1700000000000 100.00 -\nstart 12 1700000000005 100.00 -\n"
                 b"end 12 1700000000115 100.11 8\nend 11 1700000000200 100.20 0\n"
                 b"start 13 1700000000400 100.40 -\n")
        samples = timing.parse(trace)
        self.assertEqual([(row["durationMs"], row["exitCode"]) for row in samples],
                         [(200, 0), (110, 8), (None, None)])
        self.assertEqual(timing.parse(b""), [])

    def test_ambiguous_and_unmatched(self):
        """Never guess an enclosing command for concurrent, incomplete or detached invocations."""
        sample = dict(startedAtMs=7, completedAtMs=9, exitCode=7, durationMs=2)
        samples = [sample, dict(sample, completedAtMs=None), dict(sample, startedAtMs=1)]
        enclosing = dict(startedAtMs=5, completedAtMs=12, exitCode=0)
        result = timing.correlate(samples, [{}, enclosing])
        self.assertEqual([row["commandIndex"] for row in result], [2, None, None])
        self.assertEqual(result[0]["exitCode"], 7)
        self.assertIsNone(timing.correlate([sample], [enclosing, enclosing])[0]["commandIndex"])

    def test_late_command_start(self):
        """Keep the real process duration when the controller clock starts part way through a check."""
        sample = dict(startedAtMs=100, completedAtMs=830, durationMs=730, exitCode=6)
        outer = dict(startedAtMs=254, completedAtMs=837, exitCode=0)
        for command in ("./check", "sh /work/check", "edit && MODE=1 ./check 2>/dev/null",
                        "/bin/bash -lc 'cat script\n./check || true'"):
            with self.subTest(command=command):
                row, = timing.correlate([sample], [dict(outer, command=command)])
                self.assertIsNone(row["commandIndex"])
                self.assertEqual(row["exitCommandIndex"], 1)
                self.assertEqual((row["durationMs"], row["exitCode"]), (730, 6))
        for command in ("cat ./check", "echo ./check", "./checker", "tail /tmp/check", None):
            row, = timing.correlate([sample], [dict(outer, command=command)])
            self.assertIsNone(row["exitCommandIndex"])
        launch = dict(outer, command="./check")
        for commands in ([launch, outer], [dict(launch, completedAtMs=829)], [dict(launch, startedAtMs=831)]):
            row, = timing.correlate([sample], commands)
            self.assertIsNone(row["exitCommandIndex"])
        self.assertEqual(timing.correlate([], [launch]), [])

    def test_invalid_evidence(self):
        """Malformed, oversized, reordered, duplicate and clock-skewed records must fail closed."""
        start = b"start 1 1700000000000 12.00 -\n"
        for raw in (b"bad\n", b"x" * (timing.LIMIT + 1), start[:-1], start * 2,
                    b"end 1 1700000000001 12.00 0\n", start + b"end 1 1700000000001 11.90 0\n",
                    start + b"end 1 1700000000001 12.00 999\n", start + b"end 1 1700000010000 12.01 0\n"):
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                timing.parse(raw)
