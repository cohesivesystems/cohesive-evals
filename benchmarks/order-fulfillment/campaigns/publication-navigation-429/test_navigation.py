"""Guard #429 pairing, command gating, and first-pass measurement without model access."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from author_session import session_services, publication_mounts
from navigation import HERE, schedule, sha
from outcomes import milestones, passed


class FixtureTests(unittest.TestCase):
    """Verify restore selection and author tool integrity."""

    def test_schedule(self):
        """Require exactly one matched pair per repeat."""
        items = list(schedule())
        self.assertEqual(len({row["id"] for row in items}), 10)
        for left, right in zip(items[::2], items[1::2], strict=True):
            self.assertEqual(left["repeat"], right["repeat"])
            self.assertEqual({left["condition"], right["condition"]}, {"standard", "guided"})

    def test_vacuum_opt_in(self):
        """Do not change restore behavior for older checkpoints."""
        with patch("author_session.carried_database") as database:
            for checkpoint in ({}, {"databasePreparation": "vacuum-analyze"}):
                with session_services("host", Path("snapshot"), "digest", Path("out"), checkpoint):
                    self.assertEqual(database.call_args.kwargs["vacuum_analyze"], bool(checkpoint))

    def test_tool_mounts(self):
        """A wrong executable digest must stop dispatch."""
        pins = {"publication-test": sha(HERE / "publication-test")}
        self.assertTrue(publication_mounts(HERE, pins)[1].endswith(":ro"))
        with self.assertRaises(ValueError):
            publication_mounts(HERE, {"publication-test": "changed"})


class RunnerTests(unittest.TestCase):
    """Check the runner with a synthetic .NET command and measured shell output."""

    def test_gate(self):
        """Reject failed runs and missing, ambiguous or out-of-range totals."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "tests/Example"
            dll = project / "bin/Debug/net10.0/Example.dll"
            dll.parent.mkdir(parents=True)
            dll.touch()
            (project / "Example.csproj").touch()
            dotnet = root / "dotnet"
            dotnet.write_text('#!/bin/sh\n[ "$1" = build ] && exit 0\nprintf "%s\\n" "$RECEIPT"\nexit "$CODE"\n')
            dotnet.chmod(0o755)
            timeout = root / "timeout"
            timeout.write_text('#!/bin/sh\nshift\nexec "$@"\n')
            timeout.chmod(0o755)
            valid = "PUBLICATION_SCANS=48000"
            for text, status, expected in [(valid, 0, 0), (valid, 1, 4), ("", 0, 5),
                                           (valid + "\n" + valid, 0, 5), ("PUBLICATION_SCANS=0", 0, 6),
                                           ("PUBLICATION_SCANS=48001", 0, 6)]:
                env = dict(os.environ, PATH=f"{tmp}:/usr/bin:/bin", RECEIPT=text, CODE=str(status))
                result = subprocess.run([HERE / "publication-test"], env=env, cwd=root, text=True,
                                        capture_output=True, timeout=5)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(passed(result.returncode, result.stdout), 48000 if expected == 0 else None)

    def test_observed(self):
        """Preserve unsuccessful attempts and the first passing command's adjacent usage."""
        def event(item):
            """Wrap a completed author action."""
            return dict(method="item/completed", params=dict(item=item))

        def usage(value):
            """Generate a ten-token increment."""
            def counts(n):
                """Construct consistent uncached usage."""
                return dict(inputTokens=n, outputTokens=0, cachedInputTokens=0, totalTokens=n)

            return dict(method="thread/tokenUsage/updated",
                        params=dict(tokenUsage=dict(total=counts(value), last=counts(10))))

        events = [event(dict(type="userMessage", startedAtMs=100))]
        for idx, code in enumerate((6, 0, 0), 1):
            events.append(usage(idx * 10))
            events.append(event(dict(type="commandExecution", command="publication-test",
                                     completedAtMs=100 + idx * 1000, exitCode=code,
                                     aggregatedOutput="PUBLICATION_TEST passed scans=100")))
        self.assertIsNone(milestones(events[:3])["firstSeconds"])
        self.assertFalse(milestones(events)["firstFiveSignal"])
        events[2]["params"]["item"]["command"] = "cat <<EOF\nfixture.AssertDelivered(5);\nEOF\npublication-test"
        row = milestones(events)
        self.assertTrue(row["firstFiveSignal"])
        self.assertEqual((row["preceding"], row["following"], row["firstSeconds"]), (20, 30, 2))
