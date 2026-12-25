"""Challenge the W7 oracle independently of candidate serialization and storage."""

import unittest

from qualify_versions import WrongObservation, check_event, check_wire


class WireTests(unittest.TestCase):
    """One fact can have two representations while each delivery must retain its own bytes."""

    def setUp(self):
        """Construct ledger observations without calling an application or expected-body builder."""
        self.a = dict(path="/shipments", key="s", label="initial", fresh=True, digest="one", ack=True,
                      body=dict(eventId="s", orderId="legacy", quantity=1, remaining=1))
        self.b = dict(self.a, path="/partner", digest="two", body=dict(
            eventId="s", version=2, type="shipment", orderId="legacy", data=dict(shippedUnits=1, outstandingUnits=1)))

    def pair(self, b):
        """Submit both customers to the same independently specified shipment check."""
        return check_event(dict(a=[self.a], b=[b]), dict(a=1, b=2), "initial", "legacy", 1)

    def test_mixed(self):
        """Accept both shapes under one event ID, rejecting drift of schema or identity."""
        self.assertEqual(self.pair(self.b), "s")
        for changed in [dict(body=self.a["body"]), dict(key="other"),
                        dict(body=dict(self.b["body"], private=1)),
                        dict(body=dict(self.b["body"], data=dict(shippedUnits=True, outstandingUnits=1)))]:
            with self.subTest(changed=changed), self.assertRaises(WrongObservation):
                self.pair(dict(self.b, **changed))

    def test_cancel(self):
        """The nested cancellation status must be the original public fact."""
        body = dict(eventId="s", version=2, type="draft-cancelled", orderId="d", data=dict(status="Cancelled"))
        self.assertEqual(check_event(dict(b=[dict(self.b, body=body)]), dict(b=2), "initial", "d", None), "s")
        with self.assertRaises(WrongObservation):
            check_event(dict(b=[self.b]), dict(b=2), "initial", "d", None)

    def test_redelivery(self):
        """Refuse a re-encoding, rotated identity, stale key, new effect or missing acknowledgement."""
        replay = dict(self.b, fresh=False, label="rotated")
        check_wire(replay, "b", "rotated", original=self.b)
        for field, value in [("digest", "new"), ("key", "new"), ("label", "initial"), ("fresh", True), ("ack", False)]:
            with self.subTest(field=field), self.assertRaises(WrongObservation):
                check_wire(dict(replay, **{field: value}), "b", "rotated", original=self.b)


if __name__ == "__main__":
    unittest.main()
