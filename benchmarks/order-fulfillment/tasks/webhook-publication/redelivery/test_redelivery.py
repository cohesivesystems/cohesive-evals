"""Exercise W6 history checks independently of each reference."""

import unittest

from qualify_redelivery import WrongObservation, verify_history


class HistoryTests(unittest.TestCase):
    """Probe incorrect history under retries and operator actions."""

    def setUp(self):
        """Pin an automatic timeout, a retry and a successful redelivery."""
        self.rows = [dict(ack=False), dict(ack=True), dict(ack=True)]
        self.items = [dict(id="1", kind="automatic", outcome="failed"),
                      dict(id="2", kind="automatic", outcome="acknowledged"),
                      dict(id="3", kind="manual", outcome="acknowledged")]

    def test_sequence(self):
        """Every observed attempt has a separate stable identity."""
        self.assertEqual(verify_history(self.items, self.rows, 2, self.items[:2]), {"1", "2", "3"})

    def test_corruption(self):
        """Reject omitted failures, altered outcomes, recycled IDs and private data."""
        for field, value in [("outcome", "failed"), ("id", "1"), ("kind", "automatic"), ("url", "private")]:
            with self.subTest(field=field), self.assertRaises(WrongObservation):
                verify_history(self.items[:2] + [dict(self.items[2], **{field: value})], self.rows, 2, [])
        with self.assertRaises(WrongObservation):
            verify_history(self.items[1:], self.rows, 2, [])
        with self.assertRaises(WrongObservation):
            verify_history(self.items, self.rows, 2, [dict(self.items[0], id="new")])


if __name__ == "__main__":
    unittest.main()
