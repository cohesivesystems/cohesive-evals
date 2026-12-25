"""Negative controls for receipt reconciliation and a small timing oracle."""
import gzip
import json
from pathlib import Path
import unittest

from audit import check
from run import schedule
from summarize import metrics


class ReservationTests(unittest.TestCase):
    """Corrupt copies of one measured arm without invoking the candidate."""

    def setUp(self):
        """Load fresh evidence for an independent mutation."""
        self.trial = next(schedule())
        with gzip.open(Path(__file__).parent / "evidence/observations.jsonl.gz", "rt") as stream:
            self.data = json.loads(stream.readline())

    def test_duplicate(self):
        """A duplicate receipt cannot hide a missing one."""
        receipts = self.data["receipts"]
        receipts[0] = receipts[1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check(self.trial, self.data)

    def test_debit(self):
        """Verify the intermediate balances even when receipt and response agree."""
        row = self.data["rows"][0]
        receipt = next(r for r in self.data["receipts"] if r["instance"] == row["id"])
        for record in (row, receipt):
            record["decision"]["after"]["available"] = -1
        with self.assertRaisesRegex(ValueError, "debit history"):
            check(self.trial, self.data)

    def test_event(self):
        """Fail on an unrecorded event."""
        self.data["receipts"][0]["decision"]["emissions"] = []
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            check(self.trial, self.data)

    def test_stock(self):
        """Detect an extra persisted write to an unused key."""
        self.data["entities"][-1]["version"] += 1
        with self.assertRaisesRegex(ValueError, "version"):
            check(self.trial, self.data)

    def test_units(self):
        """Throughput counts completions once, including time spent retrying."""
        rows = [dict(attempts=1, latency_ns=i * 1_000_000) for i in range(1, 21)]
        rows[0]["attempts"] = 3
        self.assertEqual(metrics(dict(rows=rows, elapsed_ns=2_000_000_000)),
                         dict(per_second=10, retries=2, retried=1, max_attempts=3,
                              p50_ms=10, p95_ms=19, p99_ms=20))
