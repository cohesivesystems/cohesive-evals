"""Mutation controls for independent publication telemetry observations."""
import unittest
from copy import deepcopy

from telemetry import WrongObservation, edit, expected_record, validate


class TelemetryTests(unittest.TestCase):
    """Exercise correlation, label scope, sampling, retry accounting and causal timing."""

    def setUp(self):
        """Create a successful search retry followed by one sampled metric."""
        self.case = edit("W51", "api", "line")
        self.case["start"] = 1000
        self.rows = [dict(event="index", site="W51", status=503, at=1360),
                     dict(event="index", site="W51", status=200, at=1500),
                     dict(event="export", status=204, at=1550, data=expected_record(self.case, 1, 490))]

    def test_accepted(self):
        """An independently observed retry and matching post-ack export pass."""
        validate([self.case], self.rows, "W51", False)

    def test_labels_and_trace(self):
        """Reject a site label or wrong source, trace or writer."""
        for key, extra in [("labels", {"site": "W51"}), ("labels", {"writer": "scanner"}),
                           ("trace", {"version": "old"}), ("trace", {"traceparent": "other"})]:
            with self.subTest(key=key, extra=extra), self.assertRaises(WrongObservation):
                rows = deepcopy(self.rows)
                rows[-1]["data"][key].update(extra)
                validate([self.case], rows, "W51", False)

    def test_missing_or_extra(self):
        """A missing attempt or duplicate accepted export cannot count as success."""
        for rows in (self.rows[1:], self.rows[:-1], self.rows + self.rows[-1:]):
            with self.assertRaises(WrongObservation):
                validate([self.case], rows, "W51", False)

    def test_lag_and_retry(self):
        """Reject timing that excludes backoff, nonfinite lag or invented counters."""
        for update in (dict(lagMs=90), dict(lagMs=float("nan")), dict(retries=True), dict(retries=0)):
            with self.subTest(update=update), self.assertRaises(WrongObservation):
                rows = deepcopy(self.rows)
                rows[-1]["data"].update(update)
                validate([self.case], rows, "W51", False)

    def test_before_publication(self):
        """A record sent before indexing succeeds violates the causal boundary."""
        with self.assertRaisesRegex(WrongObservation, "delivery-window"):
            validate([self.case], [self.rows[i] for i in (0, 2, 1)], "W51", False)

    def test_unsampled(self):
        """An unsampled record must never leak a trace, including on a retry."""
        self.case["sampled"] = False
        with self.assertRaisesRegex(WrongObservation, "correlation"):
            validate([self.case], self.rows, "W51", False)

    def test_collector_retry(self):
        """Sink failure cannot generate a new lag sample or a second search update."""
        rows = deepcopy(self.rows)
        rows.insert(2, dict(rows[-1], status=503))
        validate([self.case], rows, "W51", True)
        rows[2]["data"] = dict(rows[2]["data"], lagMs=510)
        with self.assertRaisesRegex(WrongObservation, "stable-export"):
            validate([self.case], rows, "W51", True)

    def test_exact_page_boundary(self):
        """A one-thousandth difference changes both independent location predictions."""
        for kind in ("line", "stock"):
            before = edit("W88", "api", kind)
            restored = edit("W88", "scanner", kind)
            self.assertNotEqual(before["old"], before["new"])
            self.assertEqual(before["new"], restored["old"])
            self.assertEqual(before["old"], restored["new"])
