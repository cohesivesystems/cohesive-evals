"""Check conditional routing, cumulative metering and isolation without model calls."""
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from conditional import checklist, excerpts, inventory
from test_repair import Requests, usage, stopped
from paired_navigation import BUDGET
from cohesive_evals.harness.codex import observe


class PolicyTests(unittest.IsolatedAsyncioTestCase):
    """Require evidence for stopping and allow at most one correction handoff."""

    def setUp(self):
        """Create a tiny starter with no test project."""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "src").mkdir()
        (self.root / "src/Worker.cs").write_text("before")
        self.original = inventory(self.root)

    def test_complete(self):
        """A working test receipt alone cannot establish that requested files exist."""
        project = self.root / "tests/Checks"
        project.mkdir(parents=True)
        (project / "Tests.csproj").touch()
        (project / "Program.cs").write_text("checks")
        (self.root / "src/Worker.cs").write_text("after")
        self.assertEqual(checklist(self.root, self.original)[1], ["SUBMISSION.md"])
        (self.root / "SUBMISSION.md").write_text("dotnet app.dll --migrate\npublication-test")
        self.assertFalse(checklist(self.root, self.original)[1])
        snapshot = inventory(self.root)
        (project / "bin").mkdir()
        (project / "bin/output").touch()
        self.assertEqual(inventory(self.root), snapshot)

    def test_locations(self):
        """Only return bounded excerpts for changed files referenced by diagnostics."""
        self.assertEqual(excerpts(self.root, "/tmp/work/src/Worker.cs(1,3): error", ["src/Worker.cs"]),
                         ["src/Worker.cs:1 before"])
        self.assertFalse(excerpts(self.root, "/etc/other.cs(1,1)", ["src/Worker.cs"]))

    async def drive(self, messages):
        """Simulate a pause, optional repair, recheck and optional final response."""
        class Policy:
            """Supply decisions in order, reacting only to a recorded edit."""

            def __init__(self):
                """Capture the planned verification callbacks."""
                self.callback = AsyncMock(side_effect=[(text, {}) for text in messages])

            def changed(self, output, event):
                """Ignore reads before the correction."""
                return event["params"].get("item", {}).get("type") == "fileChange"

            async def __call__(self, output, remaining):
                """Forward to the finite script."""
                return await self.callback(output, remaining)

        events = [usage(32500), dict(id=98, result={}), stopped("d", "interrupted")]
        if len(messages) > 1:
            events.extend([dict(id=6, result=dict(turn=dict(id="r"))), usage(36000),
                           dict(method="item/completed", params=dict(item=dict(type="fileChange"))),
                           stopped("r", "interrupted"), dict(id=98, result={})])
        if messages[-1]:
            events.extend([dict(id=7, result=dict(turn=dict(id="f"))), usage(39300), stopped("f", "completed")])
        app = SimpleNamespace(stdin=Requests(), stdout=asyncio.StreamReader())
        for event in events:
            app.stdout.feed_data(json.dumps(event).encode() + b"\n")
        app.stdout.feed_eof()
        policy = Policy()
        result = await observe(app, "one", "d", self.root, asyncio.get_running_loop().time(),
                               BUDGET, repair=policy, params=dict(threadId="one"))
        self.assertEqual(result["stop"], "completed")
        return result, policy.callback.await_count

    async def test_preserve(self):
        """Never send another request for an already complete draft."""
        result, count = await self.drive([None])
        self.assertEqual(count, 1)
        self.assertEqual(result["budget"]["charged"], 32500)

    async def test_first_correction(self):
        """A verified correction ends the session with its unspent tokens."""
        result, count = await self.drive(["fix", None])
        self.assertEqual(count, 2)
        self.assertFalse(result["verification"]["recheck"]["continued"])
        self.assertEqual(result["budget"]["charged"], 36000)

    async def test_continue(self):
        """A remaining problem may use only the balance after the second check."""
        result, count = await self.drive(["fix", "still failing"])
        self.assertEqual(count, 2)
        self.assertEqual(result["verification"]["recheck"]["remaining"], 4000)
        self.assertEqual(result["budget"]["charged"], 39300)
