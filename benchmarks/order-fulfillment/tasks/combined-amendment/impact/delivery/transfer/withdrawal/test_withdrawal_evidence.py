"""Verify withdrawal decisions against the customer and stock ledgers offline."""

import unittest

from qualify_c6 import HERE, SCHEDULE, c2, c4, prior, read_json, sha, stock
from delivery_checks import validate
import test_c5_evidence


class WithdrawalEvidenceTests(unittest.TestCase):
    """Check C5 ancestry, all inherited timelines and the separate C6 races."""

    @classmethod
    def setUpClass(cls):
        """Load the sealed inputs and the independent receiver records."""
        cls.data = read_json(HERE / "results.json")

    def test_lineage(self):
        """Reject a changed reference, grader, contract or package manifest."""
        for name, digest in self.data["inputs"].items():
            self.assertEqual(sha(HERE / name), digest, name)
        self.assertEqual(self.data["manifest"], (HERE / "sdk.sha256").read_text().strip())
        self.assertEqual(self.data["version"], "0.1.0-eval." + self.data["sdk"][:8])
        self.assertEqual(set(self.data["references"]), set(c4.ARMS))
        self.assertEqual(set(self.data["baselines"]), set(c4.ARMS))
        for arm, grade in self.data["references"].items():
            parent = HERE.parent / "bindings" if arm == "cohesive" else HERE.parent
            previous = read_json(parent / "results.json")["references"][arm]
            self.assertEqual(grade["parent"], previous["source"])
            self.assertNotEqual(grade["source"], grade["parent"])
            self.assertEqual(grade["kind"], "passed")
            self.assertEqual(grade["arm"], arm)
            self.assertEqual(grade["previews"], {"9": 10, "10": 9})
            self.assertEqual(self.data["baselines"][arm], dict(
                kind="behavioral", assertion="absent", expected=401, observed=404))

    def test_clock_probe(self):
        """Keep the initial lease-clock failure separate from the final application."""
        self.assertEqual(self.data["firstClockProbe"], dict(
            kind="behavioral", assertion="withdraw", expected=[202, 202], observed=[503, 503]))

    def test_inherited(self):
        """Replay the unchanged C4 and C5 assertions against each new grade."""
        test_c5_evidence.TransferEvidenceTests.test_provider_ledger(self)
        test_c5_evidence.TransferEvidenceTests.test_customer_delivery(self)

    def test_withdrawal(self):
        """Bind the disclosed move to its actual deliveries, stock operations and receipts."""
        roots = read_json(c2.HERE.parent / "results.json")["references"]
        for arm, grade in self.data["references"].items():
            order = roots[arm]["repeat"]["handoff"]["keys"][prior.i8.POST]
            self.assertEqual(set(grade["withdrawals"]), set(SCHEDULE))
            for label, case in SCHEDULE.items():
                with self.subTest(arm=arm, scenario=label):
                    run = grade["withdrawals"][label]
                    calls = run["notifications"]
                    moves = [("west", "east", ("all", "leaving", "zone"))]
                    self.assertTrue(validate(label, calls, order, moves))
                    event = stock.ledger(case, order, run["attempts"], calls[0]["key"])
                    view = dict(eventId=event, provider="harbor", quantity=1, **{"from": "west", "to": "east"})
                    accepted = case.terminal == "Cancelled"
                    self.assertEqual(run["responses"], [202, 202] if accepted else [409, 409])
                    self.assertEqual(run["before"], dict(view, status=stock.WAITING[case.hold]))
                    self.assertEqual(run["pending"], dict(view, status="Cancelling") if accepted else run["before"])
                    self.assertEqual(run["decision"], dict(view, status=case.terminal))
                    self.assertEqual("second" in run, label == "undo-interrupted")
                    if label == "undo-interrupted":
                        self.assertEqual(run["second"], run["pending"])
                        self.assertTrue(any(row["action"] == "undo" and row["held"] for row in run["attempts"]))
