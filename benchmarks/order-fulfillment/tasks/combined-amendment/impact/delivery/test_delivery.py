"""Exercise the C4 oracle with invalid traffic independently of any reference implementation."""

from copy import deepcopy
import unittest

from delivery_checks import c3, prior, validate


class ReceiverTests(unittest.TestCase):
    """Reject recipient and identity errors that could hide behind a successful HTTP response."""

    def setUp(self):
        """Build a held delivery followed by a stable redelivery."""
        self.moves = [("west", "east", c3.READY[2])]

        def attempt(name, ack=True, fresh=True):
            """Return a synthetic customer observation."""
            return dict(path="/moves/" + name, method="POST", media="application/json", key="move-1",
                        body={"eventId": "move-1", "orderId": "one", "partner": "partner-b",
                              "from": "west", "to": "east"}, fresh=fresh, ack=ack, conflict=False)

        self.rows = [attempt("all"), attempt("zone", False), attempt("leaving"), attempt("zone", True, False)]

    def test_recovery(self):
        """An outstanding zone obligation must survive the new policy."""
        self.assertTrue(validate("held", self.rows[:-1], "one", self.moves, ("/moves/zone",)))
        self.assertFalse(validate("missing", self.rows[:-1], "one", self.moves))
        self.assertTrue(validate("done", self.rows, "one", self.moves))

    def test_corruption(self):
        """Pin each broken delivery to its own failing obligation."""
        for code, change in [("stable", dict(key="rotated")), ("payload", dict(body=self.rows[0]["body"] | {"orderId": "another"})),
                             ("recipient", dict(path="/moves/disabled")), ("dedup", dict(fresh=True))]:
            rows = deepcopy(self.rows)
            rows[-1].update(change)
            with self.assertRaises(prior.i7.prior.WrongObservation) as fault:
                validate("lost", rows, "one", self.moves)
            self.assertEqual(fault.exception.assertion, "lost/" + code)

    def test_excess(self):
        """No attempt may follow acknowledgement or escape an unchanged or aborted assignment."""
        with self.assertRaisesRegex(prior.i7.prior.WrongObservation, "late/after-ack"):
            validate("late", self.rows + self.rows[-1:], "one", self.moves)
        with self.assertRaisesRegex(prior.i7.prior.WrongObservation, "abort/recipient"):
            validate("abort", self.rows[:1], "one", [])
