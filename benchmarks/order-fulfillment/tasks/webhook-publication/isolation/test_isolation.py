"""Check recipient-local observations with synthetic event traces."""

import unittest

from qualify_isolation import WrongObservation, inspect


def shipment(key="s", left=1, digest="first", fresh=True, ack=True, path="/shipments"):
    """Return a receiver observation after signature verification."""
    return dict(key=key, path=path, fresh=fresh, ack=ack, digest=digest,
                body=dict(orderId="legacy", eventId=key, remaining=left, quantity=1))


class IsolationTests(unittest.TestCase):
    """Check identity, retry content and which subscriber actually acknowledged."""

    def test_partial_recovery(self):
        """An acknowledgement applies only to the responding recipient."""
        logs = dict(a=[shipment(ack=False)], b=[shipment(path="/partner")])
        self.assertEqual(inspect(logs, set()), dict(a=set(), b={"s"}))
        logs["a"].append(shipment(fresh=False))
        self.assertEqual(inspect(logs, set()), dict(a={"s"}, b={"s"}))

    def test_faults(self):
        """Reject shared identities, rotated IDs, duplicate effects and byte rewrites."""
        for label, rows in [
            ("common-id", [shipment(), shipment("rotated")]),
            ("distinct", [shipment(), shipment(left=0, fresh=False)]),
            ("commit", [shipment(), shipment()]),
            ("bytes", [shipment(), shipment(fresh=False, digest="other")]),
        ]:
            with self.subTest(label=label):
                with self.assertRaises(WrongObservation) as error:
                    inspect(dict(a=rows), set())
                self.assertEqual(error.exception.assertion, "delivery/" + label)


if __name__ == "__main__":
    unittest.main()
