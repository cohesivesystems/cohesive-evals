"""Challenge C7's independent history reconstruction with deliberately broken traces."""

from copy import deepcopy
import unittest

from admission_checks import chain, prior, reconcile


def example():
    """Build an illustrative two-event ledger with distinct, non-interchangeable tickets."""
    calls = []
    rows = []
    for event, start, end, recipients, old, ticket in [
        ("m1", "west", "east", ("leaving", "zone", "all"), "original", "t1"),
        ("m2", "east", "central", ("all", "zone", "transfer"), "ticket-t1", "t2"),
    ]:
        pair = {"from": start, "to": end}
        for recipient in recipients:
            calls.append(dict(path="/moves/" + recipient, key=event, method="POST", media="application/json",
                              body=dict(eventId=event, orderId="order", partner="partner-b", **pair),
                              fresh=True, conflict=False, ack=True))
        for action in ("reserve", "release"):
            replacement = "ticket-" + ticket
            reserve = action == "reserve"
            holds = {end: replacement}
            if reserve:
                holds[start] = old
            rows.append(dict(action=action, key=event + "-" + action, fresh=True,
                             receipt=replacement if reserve else "Released", stock={"order": holds},
                             body=dict(orderId="order", provider="harbor", quantity=1,
                                       reference="" if reserve else replacement, **pair)))
    return calls, rows


class AdmissionControls(unittest.TestCase):
    """Reject identity reuse, phantom effects, incorrect routing and premature progress."""

    def test_controls(self):
        """Exercise the same validator that grades live observations."""
        calls, rows = example()
        moves = chain("empty")
        self.assertEqual(reconcile("order", moves, calls, rows, 2), ["m1", "m2"])
        faults = [(calls[:-1], rows), (calls + calls[:1], rows), (calls, rows[:-1]),
                  (calls, rows + rows[:1]), (calls, rows[2:] + rows[:2])]
        for index, field, wrong in [(2, "provider", "delta"), (3, "reference", "ticket-t1"),
                                    (2, "from", "west")]:
            broken = deepcopy(rows)
            broken[index]["body"][field] = wrong
            faults.append((calls, broken))
        faults.append((calls, rows[:2] + [dict(rows[2], key="m1-reserve")] + rows[3:]))
        faults.append((calls, rows[:2] + [dict(rows[2], stock={})] + rows[3:]))
        for index, (customer, provider) in enumerate(faults):
            with self.subTest(fault=index), self.assertRaises(prior.i7.prior.WrongObservation):
                reconcile("order", moves, customer, provider, 2)
        with self.assertRaises(prior.i7.prior.WrongObservation):
            reconcile("order", moves, calls, rows, 1)
