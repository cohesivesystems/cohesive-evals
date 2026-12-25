"""Probe the W5 oracle with signed-receiver observations independent of the senders."""

import unittest

from qualify_ordering import verify_order
from qualify_isolation import WrongObservation
from test_isolation import shipment


class OrderTests(unittest.TestCase):
    """First receipt and first successful acknowledgement are different observations."""

    def test_independent(self):
        """The peer can advance and either receiver can accept another order while A waits."""
        other = shipment("other", left=0)
        other["body"]["orderId"] = "new"
        logs = dict(a=[shipment(ack=False), other],
                    b=[shipment(path="/partner"), shipment("t", left=0, path="/partner")])
        self.assertEqual(verify_order(logs, ["new"], blocked="a"), dict(a={"other"}, b={"s", "t"}))
        retry = shipment(fresh=False)
        final = dict(logs, a=logs["a"] + [retry, shipment("t", left=0)])
        self.assertEqual(verify_order(final, ["new"], prior=logs)["a"], {"s", "t", "other"})

    def test_early_attempt_is_never_repaired_by_a_later_retry(self):
        """Reject even if a sender eventually obtains the right acknowledgement order."""
        first = shipment(ack=False)
        second = shipment("t", left=0, ack=False)
        for rows in [[second], [first, second, shipment(fresh=False), dict(second, fresh=False, ack=True)]]:
            with self.assertRaises(WrongObservation) as error:
                verify_order(dict(a=rows), [])
            self.assertEqual(error.exception.assertion, "sequence/first-ack-before-second-attempt")

    def test_settled_replay(self):
        """Retried acknowledged work after replacement is a separate failure."""
        with self.assertRaises(WrongObservation) as error:
            verify_order(dict(a=[shipment(), shipment(fresh=False)]), [], prior=dict(a=[shipment()]))
        self.assertEqual(error.exception.assertion, "restart/repeated-settled")


if __name__ == "__main__":
    unittest.main()
