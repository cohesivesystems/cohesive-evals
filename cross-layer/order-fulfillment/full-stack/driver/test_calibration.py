"""Check archived budget calibration and reject corrupt session traces."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from budget import CALIBRATION
from calibration import HERE, history, replay, report


class ReplayTests(unittest.TestCase):
    """Protect the boundary between observed controller events and unobserved follow-up work."""

    def test_archived_prefixes(self):
        """The same 66 development sessions ended before the candidate threshold."""
        self.assertEqual(history(), dict(sessions=66, minCharged=9777, medianCharged=22530,
                                         maxCharged=57034, minUpdates=4, maxUpdates=6,
                                         reachedCandidate=0))

    def test_replayed_crossing(self):
        """Changing the stop, totals, or number of updates after interruption invalidates evidence."""
        usage = dict(inputTokens=90000, cachedInputTokens=40000, outputTokens=10000, totalTokens=100000)
        event = dict(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=usage)))
        line = json.dumps(event).encode() + b"\n"
        session = dict(stop="token-budget", usage=usage, elapsedSeconds=10)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl.gz"
            path.write_bytes(gzip.compress(line))
            result = replay(path, session, CALIBRATION)
            self.assertEqual(result["firstCrossing"], 1)
            self.assertEqual(result["otherPolicyFirstCrossing"], 1)
            for change in (dict(stop="wall-budget"), dict(stop="completed"), dict(usage={})):
                with self.assertRaises(ValueError):
                    replay(path, session | change, CALIBRATION)
            path.write_bytes(gzip.compress(line * 2))
            with self.assertRaisesRegex(ValueError, "first crossing"):
                replay(path, session, CALIBRATION)

    def test_matched_rehearsal(self):
        """All new dispatches must match their original fixtures and reproduce the report."""
        root = HERE / "evidence/budget-01"
        self.assertEqual(report(root), json.loads((root / "report.json").read_bytes()))
