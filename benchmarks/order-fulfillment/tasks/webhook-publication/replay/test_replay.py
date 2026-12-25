"""Probe the replay oracle with signed-ledger observations independent of application code."""

import unittest

from qualify_replay import WrongObservation, inspect


def row(name, key, left, *, fresh=True, ack=True):
    """Describe one decoded shipment attempt at either wire version."""
    body = dict(eventId=key, orderId="legacy")
    if name == "a":
        body.update(quantity=1, remaining=left)
    else:
        body.update(type="shipment", version=2, data=dict(shippedUnits=1, outstandingUnits=left))
    return dict(body=body, key=key, fresh=fresh, ack=ack, label="current", digest=name + key,
                path="/shipments" if name == "a" else "/partner")


class ReplayTests(unittest.TestCase):
    """Check identity, forbidden attempts and the distinction between retries and duplicate sends."""

    facts = {("legacy", 1): "partial", ("legacy", 0): "last"}

    def test_customer(self):
        """An already deduplicated second delivery still counts as an unwanted send."""
        first = row("a", "p", 1)
        with self.assertRaisesRegex(WrongObservation, "existing/duplicate-send"):
            inspect([first, dict(first, fresh=False)], "a", self.facts, {}, {"partial"})

    def test_replay(self):
        """A replay can retry until its first acknowledgement, preserving both key and bytes."""
        old = row("b", "p", 1, ack=False)
        retry = dict(old, fresh=False, ack=True)
        live = row("b", "l", 0)
        args = ("b", self.facts, {"partial": "p", "last": "l"}, {"partial", "last"}, "partial")
        self.assertEqual(inspect([old, retry, live], *args)[1], {"partial": 2, "last": 1})
        for trace, label in (([old, live], "replay/overtaken"), ([old, retry, retry], "unexpected-retry"),
                             ([old, dict(retry, digest="changed")], "automatic/bytes"),
                             ([row("b", "fresh", 1)], "original-id")):
            with self.subTest(label=label), self.assertRaisesRegex(WrongObservation, label):
                inspect(trace, *args)

    def test_exclusion(self):
        """Even a failed attempt must be inside the authorized interval and filter."""
        with self.assertRaisesRegex(WrongObservation, "audience/b/partial"):
            inspect([row("b", "p", 1, ack=False)], "b", self.facts, {"partial": "p"}, {"last"})


if __name__ == "__main__":
    unittest.main()
