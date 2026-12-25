"""Fast, storage-independent tests for the W1 attempt oracle."""

import unittest

from verify import WrongObservation, inspect


def attempt(key, left, ack=True, **extra):
    """Build a synthetic receiver row with controllable payload overrides."""
    body = dict(eventId=key, orderId="legacy", quantity=1, remaining=left)
    body.update(extra)
    return dict(path="/shipments", key=key, ack=ack, body=body)


class AttemptTests(unittest.TestCase):
    """Separate harmless duplicate attempts from identity drift and information leakage."""

    def test_lost_ack(self):
        """Require a positive acknowledgement even when the customer committed already."""
        first = attempt("a", 1, False)
        self.assertEqual(inspect([first]), set())
        self.assertEqual(inspect([first, attempt("b", 0), attempt("a", 1)]), {0, 1})

    def test_rejects_bad_attempts(self):
        """Pin the exact assertion for each malformed delivery or retry."""
        for label, row in [
            ("distinct", attempt("a", 0)),
            ("immutable", attempt("b", 1)),
            ("key", attempt("", 0)),
            ("body", attempt("b", 0, eventId="c")),
            ("body", attempt("b", 0, privateNote="hidden")),
            ("amount", attempt("b", False)),
            ("amount", attempt("b", 0, quantity=True)),
        ]:
            with self.subTest(label=label, row=row):
                with self.assertRaises(WrongObservation) as error:
                    inspect([attempt("a", 1), row])
                self.assertEqual(error.exception.assertion, "customer/" + label)


if __name__ == "__main__":
    unittest.main()
