"""Recheck sealed C4 receiver evidence against the independent amendment schedule."""

import unittest

from check_faults import FAULTS
from delivery_checks import RETURN, validate
from qualify_c4 import ARMS, HERE, SCHEDULE, c2, c3, prior, read_json, sha


class DeliveryEvidenceTests(unittest.TestCase):
    """Keep the three C3 handoffs, observed traffic and planted controls comparable."""

    @classmethod
    def setUpClass(cls):
        """Read the recorded grade once, without running or inspecting an application."""
        cls.data = read_json(HERE / "results.json")

    def test_seals(self):
        """Require the exact contracts, executable patches and source parents used by this run."""
        self.assertEqual(set(self.data["references"]), set(ARMS))
        for path, digest in self.data["inputs"].items():
            self.assertEqual(sha(HERE / path), digest, path)
        for arm, grade in self.data["references"].items():
            pin = read_json(c3.HERE / "results.json")["references"][arm]
            if arm == "cohesive":
                pin = read_json(c3.HERE / "publication/results.json")
            self.assertEqual(grade["kind"], "passed")
            self.assertEqual(grade["arm"], arm)
            self.assertEqual(grade["parent"], pin["source"])
            self.assertNotEqual(grade["source"], pin["source"])
            for current, count in (("9", 10), ("10", 9)):
                self.assertEqual(grade["previews"][current],
                                 dict(archive=pin["runs"][current]["archive"], count=count))

    def test_delivery(self):
        """Rebuild the expected audience and validate all requests, including the restart boundary."""
        roots = read_json(c2.HERE.parent / "results.json")["references"]
        for arm, grade in self.data["references"].items():
            key = roots[arm]["repeat"]["handoff"]["keys"][prior.i8.POST]
            cases = grade["cases"]
            self.assertEqual(set(cases), {f"r{current}-{name}" for current, name in SCHEDULE})
            for current, profile in SCHEDULE:
                label = f"r{current}-{profile}"
                case = cases[label]
                with self.subTest(arm=arm, scenario=label):
                    rows = case["attempts"]
                    if profile == "abort":
                        self.assertFalse(200 <= case["abortStatus"] < 300)
                        self.assertEqual(rows, [])
                        continue
                    decision = 7 if current == 9 else 10
                    status, _, audience = c3.OUTCOMES[profile, current, decision]
                    self.assertEqual(case["predicted"], list(audience))
                    origin, destination = ("west", "east") if current == 9 else ("east", "central")
                    moves = [] if status == "NoProvider" else [(origin, destination, audience)]
                    initial = rows[:case["beforeRestart"]]
                    held = ("/moves/zone",) if label == "r9-base" else ()
                    self.assertTrue(validate(label, initial, key, moves, held))
                    if held:
                        self.assertGreater(len(rows), len(initial))
                    if label == "r10-base":
                        self.assertTrue(case["ownerOnly"])
                        self.assertEqual(case["nextRecipients"], list(RETURN[2]))
                        moves.append(("central", "east", RETURN[2]))
                    self.assertTrue(validate(label, rows, key, moves))

    def test_faults(self):
        """Only an observed precommit attempt and an actual key mismatch count as detections."""
        self.assertEqual(set(self.data["controls"]), set(FAULTS))
        for name, (_, assertion) in FAULTS.items():
            fault = self.data["controls"][name]
            self.assertEqual(fault["kind"], "behavioral")
            self.assertEqual(fault["assertion"], assertion)
            self.assertNotEqual(fault["expected"], fault["observed"])
