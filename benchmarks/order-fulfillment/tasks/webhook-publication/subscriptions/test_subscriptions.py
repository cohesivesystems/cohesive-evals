"""Exercise the independent recipient oracle with synthetic receiver observations."""

import unittest

from qualify_subscriptions import CASES, WrongObservation, inspect


def shipment(key="s", path="/shipments", fresh=True):
    """Build an otherwise valid synthetic shipment attempt."""
    return dict(path=path, key=key, fresh=fresh, ack=True,
                body=dict(orderId="legacy", eventId=key, quantity=1, remaining=1))


class RecipientTests(unittest.TestCase):
    """Ensure identical event identities across ledgers do not collapse their effects."""

    def test_fanout_and_retry(self):
        """Accept one local commit per receiver plus an identical duplicate."""
        logs = dict(a=[shipment(), shipment(fresh=False)], b=[shipment(path="/partner")])
        pairs = {("shipment", "a"), ("shipment", "b")}
        self.assertEqual(inspect(logs, "draft", CASES["shared-shipment"][1]), (pairs, pairs))

    def test_bad_attempts(self):
        """Detect disclosure, topic drift, identity rotation and duplicate customer commits."""
        for label, case, logs in [
            ("authorized", "empty", dict(a=[shipment()])),
            ("authorized", "split-choice", dict(b=[shipment(path="/partner")])),
            ("identity", "shared-shipment", dict(a=[shipment()], b=[shipment("t", "/partner")])),
            ("customer-commit", "shared-shipment", dict(a=[shipment(), shipment()])),
            ("path", "shared-shipment", dict(a=[shipment(path="/partner")])),
        ]:
            with self.subTest(label=label):
                with self.assertRaises(WrongObservation) as error:
                    inspect(logs, "draft", CASES[case][1])
                self.assertEqual(error.exception.assertion, "routing/" + label)


if __name__ == "__main__":
    unittest.main()
