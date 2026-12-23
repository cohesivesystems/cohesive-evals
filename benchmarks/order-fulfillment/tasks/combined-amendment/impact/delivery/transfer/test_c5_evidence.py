"""Recheck C5 provenance and independent provider evidence without starting an application."""

import unittest

from qualify_transfer import HERE, MANIFEST, c2, c4, prior, read_json, sha
from transfer_checks import CASES, WAITING, ledger
import test_c4_evidence


class TransferEvidenceTests(unittest.TestCase):
    """Keep both the inherited customer checks and the new stock ledger independently reviewable."""

    @classmethod
    def setUpClass(cls):
        """Load sealed observations from the three upgraded applications."""
        cls.data = read_json(HERE / "results.json")

    def test_seals(self):
        """Reject a changed contract, patch, SDK manifest, parent or database restore."""
        previous = read_json(c4.HERE / "policy/results.json")["references"]
        self.assertEqual(self.data["manifest"], MANIFEST)
        self.assertEqual(set(self.data["references"]), set(c4.ARMS))
        for path, digest in self.data["inputs"].items():
            self.assertEqual(sha(HERE / path), digest, path)
        for arm, grade in self.data["references"].items():
            self.assertEqual(grade["kind"], "passed")
            self.assertEqual(grade["arm"], arm)
            self.assertEqual(grade["parent"], previous[arm]["source"])
            self.assertNotEqual(grade["source"], grade["parent"])
            self.assertEqual(grade["previews"], previous[arm]["previews"])

    def test_customer_delivery(self):
        """Replay the seven C4 customer timelines on the C5 recordings, excluding old controls."""
        test_c4_evidence.DeliveryEvidenceTests.test_delivery(self)

    def test_provider_ledger(self):
        """Reconstruct the actions, receipt chain, original provider and retained stock after each commit."""
        roots = read_json(c2.HERE.parent / "results.json")["references"]
        for arm, grade in self.data["references"].items():
            order = roots[arm]["repeat"]["handoff"]["keys"][prior.i8.POST]
            runs = grade["transfers"]
            self.assertEqual(set(runs), {*CASES, "abort", "owner"})
            for label, run in runs.items():
                with self.subTest(arm=arm, scenario=label):
                    if label in ("abort", "owner", "unroutable"):
                        self.assertEqual(run["attempts"], [])
                        self.assertNotIn("decision", run)
                        if label == "abort":
                            self.assertFalse(200 <= run["abort"] < 300)
                        continue
                    case = CASES[label]
                    decision = run["decision"]
                    event = ledger(case, order, run["attempts"], decision["eventId"])
                    self.assertEqual(decision, {
                        "eventId": event, "from": "west", "to": "east", "quantity": 1,
                        "provider": case.provider, "status": case.terminal,
                    })
                    if case.hold:
                        self.assertEqual(run["pending"], dict(decision, status=WAITING[case.hold]))

    def test_planted_defects(self):
        """Distinguish a mismatched provider, an invented receipt and a skipped undo."""
        controls = self.data["controls"]
        self.assertEqual(set(controls), {"drift", "invent", "abandon"})
        for name, field in (("drift", "provider"), ("invent", "reference")):
            fault = controls[name]
            self.assertEqual(fault["kind"], "behavioral")
            self.assertEqual(fault["assertion"], "input")
            self.assertNotEqual(fault["observed"][field], fault["expected"][field])
            self.assertEqual(fault["observed"], {**fault["expected"], field: fault["observed"][field]})
        self.assertEqual(controls["abandon"], {
            "kind": "behavioral", "assertion": "sequence",
            "expected": ["reserve", "release", "undo"], "observed": ["reserve", "release"],
        })
