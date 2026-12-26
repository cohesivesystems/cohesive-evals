"""Qualify cumulative metering and the real interruption path using synthetic controller events."""

import asyncio
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cohesive_evals.harness.codex import observe
from cohesive_evals.harness.budget import CALIBRATION, GROWTH, ORIGINAL, OUTPUT, Meter, token_update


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

    def test_growth_after_shrink_and_duplicate(self):
        """Count opening output, ignore duplicate counters and never refund context shrinkage."""
        meter = Meter(GROWTH)
        first = usage(20_000, 0, 100)
        meter.update(first, first)
        meter.update(first, first)
        self.assertEqual(100, meter.charged)
        meter.update(usage(22_000, 0, 300), usage(2_000, 0, 200))
        self.assertEqual(300, meter.charged)
        meter.update(usage(24_500, 2_500, 400), usage(2_500, 2_500, 100))
        self.assertEqual(700, meter.charged)

    def test_growth_requires_consecutive_observations(self):
        """A missing or inconsistent last request cannot silently inflate the budget."""
        for last in (None, usage(100, 0, 1), usage(300, 0, 1)):
            with self.assertRaisesRegex(ValueError, "consecutive"):
                Meter(GROWTH).update(usage(300, 0, 2), last)

    def test_empty_initialization(self):
        """Only an actual request can establish context for the first positive-growth charge."""
        zero = usage(0, 0, 0)
        first = usage(19_800, 2_000, 100)
        meter = Meter(GROWTH)
        self.assertFalse(meter.update(zero))
        self.assertFalse(meter.update(zero, zero))
        self.assertIsNone(meter.usage)
        with self.assertRaisesRegex(ValueError, "consecutive"):
            meter.update(zero, first)
        self.assertFalse(meter.update(first, first))
        self.assertEqual(meter.summary(), dict(charged=100, updates=1, firstCrossing=None, overrun=0))

    def test_alternative_thresholds(self):
        """Threshold changes and renamed policies retain their step and first crossing."""
        growth = Meter(replace(GROWTH, name="trial", limit=40))
        output = Meter(replace(OUTPUT, limit=15))
        for total, last in ((usage(100, 0, 5), usage(100, 0, 5)),
                            (usage(240, 0, 10), usage(140, 0, 5)),
                            (usage(390, 0, 20), usage(150, 0, 10))):
            growth.update(total, last)
            output.update(total, last)
        self.assertEqual((2, 60), (growth.crossing, growth.charged))
        self.assertEqual((3, 20), (output.crossing, output.charged))

    def test_legacy_usage_without_last(self):
        """Total-only notifications work for legacy policies and fail clearly for growth."""
        total = usage(100, 50, 5)
        event = dict(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=total)))
        update = token_update(event)
        self.assertIsNone(token_update(dict(method="turn/completed")))
        self.assertIsNone(token_update(dict(id=1, result={})))
        for policy, expected in ((ORIGINAL, 105), (CALIBRATION, 55)):
            meter = Meter(policy)
            meter.update(*update)
            self.assertEqual(expected, meter.charged)
        with self.assertRaisesRegex(ValueError, "tokenUsage.last"):
            Meter(GROWTH).update(*update)

    async def test_growth_interrupt(self):
        """Enforce the same cutoff on both cache extremes through the actual turn controller."""
        for warm in (True, False):
            app = SimpleNamespace(stdout=asyncio.StreamReader())
            for incoming, outgoing, cumulative in ((20_000, 100, 20_000), (79_900, 100, 99_900)):
                last = usage(incoming, incoming if warm else 0, outgoing)
                total = usage(cumulative, cumulative if warm else 0, 100 if cumulative == incoming else 200)
                event = dict(method="thread/tokenUsage/updated",
                             params=dict(tokenUsage=dict(total=total, last=last)))
                app.stdout.feed_data(json.dumps(event).encode() + b"\n")
            app.stdout.feed_eof()
            with TemporaryDirectory() as tmp, patch("cohesive_evals.harness.codex.rpc") as interrupt:
                result = await observe(app, "t", "a", Path(tmp), asyncio.get_running_loop().time(), GROWTH)
                interrupt.assert_awaited_once()
            self.assertEqual("token-budget", result["stop"])
            self.assertEqual(dict(charged=60_000, overrun=0, updates=2, firstCrossing=2), result["budget"])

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
            self.assertEqual(GROWTH.prompt(packet).count("60,000"), 1)
            self.assertNotIn("100,000", GROWTH.prompt(packet))
            self.assertIn("positive input growth", GROWTH.prompt(packet))

    async def test_interrupt(self):
        """A cached crossing of the old cap continues until the first overshooting update."""
        app = SimpleNamespace(stdout=asyncio.StreamReader())
        for inputs in (100000, 150000, 190000):
            event = dict(method="thread/tokenUsage/updated",
                         params=dict(tokenUsage=dict(total=usage(inputs, 90000, 1000))))
            app.stdout.feed_data(json.dumps(event).encode() + b"\n")
        with TemporaryDirectory() as tmp, patch("cohesive_evals.harness.codex.rpc") as interrupt:
            result = await observe(app, "t", "a", Path(tmp), asyncio.get_running_loop().time(), CALIBRATION)
            interrupt.assert_awaited_once_with(app, 99, "turn/interrupt", dict(threadId="t", turnId="a"))
        self.assertEqual(result["stop"], "token-budget")
        self.assertEqual(result["budget"], dict(charged=61000, overrun=1000, updates=2, firstCrossing=2))

    async def test_wall_deadline(self):
        """No telemetry before the wall deadline must still interrupt without inventing usage."""
        app = SimpleNamespace(stdout=asyncio.StreamReader())
        with TemporaryDirectory() as tmp, patch("cohesive_evals.harness.codex.rpc") as interrupt:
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
            with TemporaryDirectory() as tmp, patch("cohesive_evals.harness.codex.rpc") as interrupt:
                start = asyncio.get_running_loop().time()
                if measured:
                    result = await observe(app, "t", "a", Path(tmp), start, CALIBRATION)
                    self.assertEqual(result["stop"], "completed")
                    self.assertEqual(result["budget"]["charged"], 3000)
                else:
                    with self.assertRaisesRegex(ValueError, "without usage"):
                        await observe(app, "t", "a", Path(tmp), start, CALIBRATION)
                interrupt.assert_not_awaited()
