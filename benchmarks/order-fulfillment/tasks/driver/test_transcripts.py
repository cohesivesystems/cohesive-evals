"""Protect the distinction between observations, adjacent token estimates and independent grades."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from transcripts import REVIEW, action, generate, intervals, labels, phase_rows


def update(incoming, cached, output, previous=None):
    """Produce one controller notification with consistent last and cumulative counts."""
    last = dict(inputTokens=incoming, cachedInputTokens=cached, outputTokens=output,
                totalTokens=incoming + output)
    before = previous["params"]["tokenUsage"]["total"] if previous else {}
    total = {k: before.get(k, 0) + value for k, value in last.items()}
    return dict(method="thread/tokenUsage/updated", emittedAtMs=200 if previous else 100,
                params=dict(tokenUsage=dict(total=total, last=last)))


def command():
    """A shell script can finish successfully after an earlier diagnostic."""
    item = dict(type="commandExecution", status="completed", exitCode=0, commandActions=[],
                aggregatedOutput="/bin/sh: 1: rg: not found\nerror CS0117: missing member")
    return dict(method="item/completed", emittedAtMs=75, params=dict(item=item))


class TranscriptTests(unittest.TestCase):
    """Verify that archived evidence reproduces and ambiguous events retain their uncertainty."""

    def test_all_sessions(self):
        """Both cohorts reproduce every row and conserve measured tokens and action counts."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, details=True)
            for name in ("sessions.csv", "phases.csv", "mcp.csv"):
                self.assertEqual((root / name).read_bytes(), (REVIEW.parent / name).read_bytes())
            detail = json.loads((root / "intervals.json").read_bytes())
            self.assertEqual(len(detail), 75)
            with (root / "sessions.csv").open() as stream:
                sessions = list(csv.DictReader(stream))
            with (root / "phases.csv").open() as stream:
                phases = list(csv.DictReader(stream))
            for session in sessions:
                keys = ("cohort", "task", "arm")
                key = "/".join(session[k] for k in keys)
                group = [r for r in phases if all(session[k] == r[k] for k in keys)]
                for metric in ("uncached", "output", "actions", "failed"):
                    self.assertEqual(sum(int(r[metric]) for r in group), int(session[metric]), key)
                self.assertEqual(sum(int(r["elapsedMs"]) for r in group), detail[key][-1]["elapsedMs"])

    def test_adjacent_input_and_mixed_actions(self):
        """A shared interval keeps its output and following input together without splitting by guess."""
        first = update(100, 40, 10)
        second = update(125, 90, 5, first)
        rows = intervals([command(), command(), first, second], {1: "build", 2: "api"})
        self.assertEqual((rows[1]["inputGrowth"], rows[1]["prefixGap"]), (15, 20))
        summary = dict(cohort="test", task="task", arm="arm")
        phases = {row["phase"]: row for row in phase_rows(summary, rows)}
        self.assertEqual(phases["initial"]["uncached"], 60)
        self.assertEqual(phases["mixed"]["uncached"], 35)
        self.assertEqual(phases["mixed"]["output"], 10)
        self.assertEqual(phases["unassigned"]["output"], 5)
        call = rows[0]["actions"][0]
        self.assertFalse(call["failed"])
        self.assertEqual(call["missing"], ["rg"])
        self.assertEqual(call["errors"], ["CS0117"])

    def test_inconsistent_trace(self):
        """Reject contradictory counters, missing reviews and actions beyond the last boundary."""
        event = update(100, 30, 10)
        with self.assertRaises(ValueError):
            intervals([event, command()], {2: "build"})
        event["params"]["tokenUsage"]["last"]["outputTokens"] += 1
        with self.assertRaises(ValueError):
            intervals([event], {})
        for review in ({}, {"api": [1], "build": [1]}, {"api": [1], "firstEdit": 1}):
            with self.assertRaises(ValueError):
                labels(review, {1: command()["params"]["item"]})

    def test_observable_snapshot_reuse(self):
        """Count only a later request naming an earlier response's snapshot in this session."""
        item = dict(type="mcpToolCall", tool="inspect", status="completed",
                    arguments=dict(expectedSnapshot="x"),
                    result=dict(content=[dict(text='{"snapshotId":"x"}')]))
        snapshots = set()
        self.assertFalse(action(item, set(), snapshots)["snapshotFollowup"])
        self.assertTrue(action(item, set(), snapshots)["snapshotFollowup"])
