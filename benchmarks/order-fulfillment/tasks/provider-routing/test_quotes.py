"""Check the independent P5 timing and audience rules with synthetic provider clocks."""

import unittest

from quotes import verify_quotes as q


class QuoteOracleTests(unittest.TestCase):
    """Detect sequential dispatch, early or delayed selection and forbidden quote traffic."""

    def setUp(self):
        """Supply overlapping requests, two timely replies and a late cheap offer."""
        self.logs = {name: [(dict(q.INTENT, orderId="id"), start * 10**6, end * 10**6)]
                     for name, start, end in zip(q.ACCOUNTS, (0, 10, 20), (160, 240, 1800))}

    def test_cutoff(self):
        """Late quotes may neither win nor hold the order open past the shared window."""
        q.check_round("late", "id", self.logs, 650_000_000)
        for instant in (100, 300, 1800):
            with self.subTest(instant=instant), self.assertRaises(q.v1.WrongObservation):
                q.check_round("late", "id", self.logs, instant * 10**6)

    def test_sequential(self):
        """A correct price alone cannot satisfy the concurrent request requirement."""
        self.logs[q.WEST] = [(dict(q.INTENT, orderId="id"), 300_000_000, None)]
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("late", "id", self.logs, 650_000_000)

    def test_excluded_and_private(self):
        """A provider missing a capability cannot receive even a quote request."""
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("eligible", "id", self.logs, 650_000_000)
        self.logs[q.WEST] = []
        self.logs[q.NORTH][0][0]["customerId"] = "private"
        with self.assertRaises(q.v1.WrongObservation):
            q.check_round("eligible", "id", self.logs, 650_000_000)
