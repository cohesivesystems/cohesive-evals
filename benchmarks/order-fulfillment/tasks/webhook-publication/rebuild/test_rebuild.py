"""Exercise snapshot obligations independently of all candidate applications."""

import unittest

from qualify_rebuild import WrongObservation, validate


class SnapshotTests(unittest.TestCase):
    """Reject omissions, duplicates, incorrect balances and identity drift."""

    known = {"first": "p", "single": "s", "cancel": "c", "last": "l"}
    first = dict(orderId="legacy", eventId="p", quantity=1, remaining=1)
    last = dict(orderId="legacy", eventId="l", quantity=1, remaining=0)
    single = dict(orderId="new", eventId="s", quantity=1, remaining=0)

    def test_unwitnessed(self):
        """A previously invisible partial must survive and match its later authorized replay."""
        rows = [self.single, self.first]
        self.assertEqual(validate(rows, "new", {"single": "s"}), "p")
        self.assertEqual(validate([self.last, *rows], "new", self.known, complete=True), "p")

    def test_defects(self):
        """Each faulty register must fail its intended check."""
        for row, label in ((self.single, "fact"), (self.last, "fact"),
                           (dict(self.first, eventId="s"), "unique"),
                           (dict(self.first, eventId="rotated"), "identity"),
                           (dict(self.first, eventId="c"), "unique"),
                           (dict(self.first, quantity=True), "units"),
                           (dict(self.first, pending=[]), "shape")):
            with self.subTest(label=label), self.assertRaisesRegex(WrongObservation, "register/" + label):
                validate([self.single, row], "new", self.known)
        with self.assertRaisesRegex(WrongObservation, "register/count"):
            validate([self.single], "new", self.known)


if __name__ == "__main__":
    unittest.main()
