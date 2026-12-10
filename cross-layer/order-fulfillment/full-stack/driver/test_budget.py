"""Qualify cumulative metering and the real interruption path using synthetic controller events."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from author_session import observe
from budget import CALIBRATION, ORIGINAL, Meter


def usage(inputs, cached, output):
    """Build cumulative counters with reasoning included in output."""
    return dict(inputTokens=inputs, cachedInputTokens=cached, outputTokens=output,
                reasoningOutputTokens=output // 2, totalTokens=inputs + output)


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    """Keep total and uncached policies comparable and reject gaps in metering."""

    def test_threshold(self):
        """Repeated notifications cannot double charge tokens or shift the first crossing."""
        meter = Meter(CALIBRATION)
        first = usage(100000, 90000, 500)
        self.assertTrue(Meter(ORIGINAL).update(first))
        self.assertFalse(meter.update(first))
        self.assertFalse(meter.update(first))
        self.assertTrue(meter.update(usage(145000, 90000, 5000)))
        self.assertEqual(meter.summary(), dict(charged=60000, overrun=0, updates=3, firstCrossing=3))

    def test_bad_accounting(self):
        """Never assume a missing cache counter is zero or ignore a reset."""
        meter = Meter(CALIBRATION)
        with self.assertRaises(ValueError):
            meter.summary()
        meter.update(usage(10, 5, 2))
        for bad in ({}, usage(10, 11, 2), usage(9, 5, 3), usage(10, 9, 2),
                    usage(10, -1, 2), usage(10, True, 2), dict(usage(10, 5, 2), totalTokens=14)):
            with self.assertRaises(ValueError):
                meter.update(bad)

    def test_prompt(self):
        """The first three packets expose exactly the policy being enforced."""
        root = Path(__file__).resolve().parent
        for path in (root / "partial-release.md", root.parent / "remainder/task.md",
                     root.parent / "ranked/task.md"):
            packet = path.read_text()
            self.assertEqual(ORIGINAL.prompt(packet), packet)
            self.assertNotIn("100,000", CALIBRATION.prompt(packet))
            self.assertEqual(CALIBRATION.prompt(packet).count("60,000"), 1)

    async def test_interrupt(self):
        """A cached crossing of the old cap continues until the first overshooting update."""
        app = SimpleNamespace(stdout=asyncio.StreamReader())
        for inputs in (100000, 150000, 190000):
            event = dict(method="thread/tokenUsage/updated",
                         params=dict(tokenUsage=dict(total=usage(inputs, 90000, 1000))))
            app.stdout.feed_data(json.dumps(event).encode() + b"\n")
        with TemporaryDirectory() as tmp, patch("author_session.rpc") as interrupt:
            result = await observe(app, "t", "a", Path(tmp), asyncio.get_running_loop().time(), CALIBRATION)
            interrupt.assert_awaited_once_with(app, 99, "turn/interrupt", dict(threadId="t", turnId="a"))
        self.assertEqual(result["stop"], "token-budget")
        self.assertEqual(result["budget"], dict(charged=61000, overrun=1000, updates=2, firstCrossing=2))

    async def test_wall_deadline(self):
        """No telemetry before the wall deadline must still interrupt without inventing usage."""
        app = SimpleNamespace(stdout=asyncio.StreamReader())
        with TemporaryDirectory() as tmp, patch("author_session.rpc") as interrupt:
            start = asyncio.get_running_loop().time() - 2701
            result = await observe(app, "t", "a", Path(tmp), start, CALIBRATION)
            interrupt.assert_awaited_once()
        self.assertEqual(result["stop"], "wall-budget")
        self.assertIsNone(result["budget"])

    async def test_completed_turn(self):
        """Preserve normal completion under the cap without silently accepting missing usage."""
        for measured in (True, False):
            app = SimpleNamespace(stdout=asyncio.StreamReader())
            if measured:
                event = dict(method="thread/tokenUsage/updated",
                             params=dict(tokenUsage=dict(total=usage(90000, 88000, 1000))))
                app.stdout.feed_data(json.dumps(event).encode() + b"\n")
            app.stdout.feed_data(b'{"method":"turn/completed","params":{"turn":{"status":"completed"}}}\n')
            with TemporaryDirectory() as tmp, patch("author_session.rpc") as interrupt:
                start = asyncio.get_running_loop().time()
                if measured:
                    result = await observe(app, "t", "a", Path(tmp), start, CALIBRATION)
                    self.assertEqual(result["stop"], "completed")
                    self.assertEqual(result["budget"]["charged"], 3000)
                else:
                    with self.assertRaisesRegex(ValueError, "without usage"):
                        await observe(app, "t", "a", Path(tmp), start, CALIBRATION)
                interrupt.assert_not_awaited()
