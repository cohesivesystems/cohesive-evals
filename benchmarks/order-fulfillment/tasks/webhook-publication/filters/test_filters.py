"""Probe the W8 audience oracle with synthetic customer observations."""

import unittest

from qualify_filters import CASES, WrongObservation, inspect


def observation(name, key, left):
    """Construct one independently decoded v1 or v2 shipment."""
    body = dict(eventId=key, orderId="legacy")
    if name == "a":
        body.update(quantity=1, remaining=left)
    else:
        body.update(version=2, type="shipment", data=dict(shippedUnits=1, outstandingUnits=left))
    return dict(key=key, body=body, label="current", path="/shipments" if name == "a" else "/partner",
                digest=key + name, fresh=True, ack=True)


class AudienceTests(unittest.TestCase):
    """Verify per-fact selection and stable identity across customers and attempts."""

    def test_partial(self):
        """A must see the old positive balance even after B receives both shipments."""
        a = observation("a", "p", 1)
        b = observation("b", "p", 1)
        logs = dict(a=[a], b=[b, observation("b", "f", 0)])
        self.assertEqual(inspect(logs, CASES["progress"][1])[0], dict(a={"first"}, b={"first", "last"}))
        logs["a"].append(observation("a", "f", 0))
        with self.assertRaises(WrongObservation) as error:
            inspect(logs, CASES["progress"][1])
        self.assertEqual(error.exception.assertion, "filter/a/last")

    def test_final(self):
        """Reclassifying an earlier shipment from the final order balance leaks an attempt."""
        first = observation("b", "p", 1)
        with self.assertRaises(WrongObservation) as error:
            inspect(dict(b=[dict(first, ack=False)]), CASES["completion"][1])
        self.assertEqual(error.exception.assertion, "filter/b/first")

    def test_witness(self):
        """The selected fact needs the same event ID as the unfiltered witness."""
        logs = dict(a=[observation("a", "p", 1)], b=[observation("b", "other", 1)])
        with self.assertRaises(WrongObservation) as error:
            inspect(logs, CASES["progress"][1])
        self.assertEqual(error.exception.assertion, "event/common")


if __name__ == "__main__":
    unittest.main()
