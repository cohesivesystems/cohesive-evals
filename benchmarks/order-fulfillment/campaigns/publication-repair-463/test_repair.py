"""Exercise the two-turn controller protocol offline with scripted cumulative usage."""
import asyncio
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from repair_phase import feedback
from paired_navigation import BUDGET
from cohesive_evals.harness import codex


def usage(charged):
    """Model a thread with a fixed cache amount and cumulative noncached input."""
    total = dict(inputTokens=charged + 900, outputTokens=100, cachedInputTokens=1000, totalTokens=charged + 1000)
    return dict(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=total)))


def stopped(turn, status):
    """Build the completion notification independently from the acknowledgement."""
    return dict(method="turn/completed", params=dict(turn=dict(id=turn, status=status)))


class Requests:
    """Collect the controller's RPC requests for assertion without a network connection."""

    def __init__(self):
        """Start with an empty request log."""
        self.sent = []

    def write(self, data):
        """Capture one newline-delimited request."""
        self.sent.append(json.loads(data))

    async def drain(self):
        """Acknowledge the in-memory write."""


class RepairTests(unittest.IsolatedAsyncioTestCase):
    """A repair cannot reset usage, extend the wall limit or cross into another author's thread."""

    async def drive(self, events):
        """Return the summary, sent requests and verifier after exactly one script."""
        app = SimpleNamespace(stdin=Requests(), stdout=asyncio.StreamReader())
        for event in events:
            app.stdout.feed_data(json.dumps(event).encode() + b"\n")
        app.stdout.feed_eof()
        check = AsyncMock(return_value=("bounded diagnostics", dict(outcome="build")))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        result = await codex.observe(app, "same", "draft", root, asyncio.get_running_loop().time(),
                                     BUDGET, repair=check, params=dict(threadId="same", environments=[]))
        return result, app.stdin.sent, check

    async def test_overshoot(self):
        """Drain usage before acknowledgement and debit it from the remaining allowance."""
        for ordering in (True, False):
            ack = dict(id=98, result={})
            end = stopped("draft", "interrupted")
            events = [usage(31000), usage(32750), usage(33000)]
            events.extend([ack, end] if ordering else [end, ack])
            events.extend([dict(id=6, result=dict(turn=dict(id="repair"))), usage(39200),
                           usage(40111), dict(id=99, result={})])
            result, requests, check = await self.drive(events)
            self.assertEqual(check.await_args.args[1], 7000)
            self.assertEqual(result["budget"]["charged"], 40111)
            self.assertEqual(result["budget"]["overrun"], 111)
            self.assertEqual(result["verification"]["charged"], 33000)
            self.assertEqual([r["method"] for r in requests], ["turn/interrupt", "turn/start", "turn/interrupt"])
            self.assertEqual(requests[1]["params"]["threadId"], "same")
            self.assertEqual(requests[2]["params"]["turnId"], "repair")

    async def test_no_remaining_budget(self):
        """A single request crossing both thresholds must not start another turn."""
        result, requests, check = await self.drive([usage(40900), dict(id=99, result={})])
        self.assertIsNone(result["verification"])
        self.assertEqual(len(requests), 1)
        check.assert_not_awaited()

    async def test_early_completion(self):
        """An early submission can use the remaining budget without interrupting a finished turn."""
        result, requests, check = await self.drive([usage(26000), stopped("draft", "completed"),
            dict(id=6, result=dict(turn=dict(id="repair"))), usage(35000), stopped("repair", "completed")])
        self.assertEqual(len(requests), 1)
        self.assertEqual(check.await_args.args[1], 14000)
        self.assertEqual(result["stop"], "completed")

    def test_diagnostics(self):
        """Reject forged pass text on failure and bound diagnostic size."""
        process = subprocess.CompletedProcess([], 3, "PUBLICATION_TEST passed scans=10\n", "x" * 5000)
        note, result = feedback(process, 6000)
        self.assertEqual(result["outcome"], "build")
        self.assertLess(len(note), 2900)
        self.assertIn("6,000", note)
