"""Check P3 evidence against each sealed P2 application, wire contract and retained race budget."""

import unittest
from unittest.mock import patch

from qualify_routing import HERE, NORTH, SOUTH, read_json, sha, v1
from capabilities import verify_capabilities as checks
from race.verify_race import ROUNDS

FOLDER = HERE / "capabilities"
ARMS = ("conventional", "cohesive", "alchemy")


class CapabilityTests(unittest.TestCase):
    """Keep semantic failures distinct from build failures and provider calls distinct from commits."""

    def checked(self, name):
        """Read an evidence record and require exact input provenance."""
        report = read_json(FOLDER / name)
        for path, expected in report["inputs"].items():
            self.assertEqual(sha(FOLDER / path), expected, path)
        return report

    def test_references_and_retained_races(self):
        """All three stacks must pass the new and inherited schedules on the same application."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                name = arm + "-results.json"
                report = self.checked(name)
                parent = read_json(HERE / "preferences" / name)
                self.assertEqual(report["arm"], arm)
                self.assertEqual(report["parent"], parent["application"])
                self.assertNotEqual(report["application"], report["parent"])
                self.assertEqual(report["handoff"], parent["handoff"])
                if arm == "cohesive":
                    self.assertEqual(report["sdk"]["revision"], "eb5d705726a6d65dbc003de4e8c80f829799bf32")
                    self.assertEqual(report["sdk"]["manifest"],
                                     "11525b0d06628fa7682a7c87612bee49ad7be4e0ba307dc8b92c4aefb8249fce")
                else:
                    self.assertNotIn("sdk", report)
                self.assertEqual(report["control"], dict(kind="behavioral", assertion="preferred/wrong-provider",
                                                         expected=0, observed=1))
                for key, orders, north in (("capabilities", 8, 5), ("preferences", 9, 8)):
                    result = report[key]
                    self.assertEqual(result["kind"], "passed")
                    self.assertEqual(result["orders"], orders)
                    self.assertEqual(result["commitments"], {NORTH: north, SOUTH: 3})
                    self.assertEqual(result["release"], SOUTH)
                self.assertEqual(report["capabilities"]["readmitted"], ["split", "retry"])
                retained = report["compensation"]
                self.assertEqual(retained["kind"], "passed")
                self.assertEqual(retained["p1"]["kind"], "passed")
                self.assertEqual(retained["lostReplies"], ["reserve", "release"])
                self.assertEqual(sum(retained["races"].values()), ROUNDS)
                self.assertEqual(retained["releases"], {NORTH: 1 + retained["races"]["reserve"], SOUTH: 1})

    def test_no_new_wire_fields(self):
        """Directory, preference and capability metadata must remain local in every reference."""
        reservation = ["/reservations", ["orderId", "quantity", "sku"]]
        release = ["/releases", ["orderId", "reservationReference"]]
        for arm in ARMS:
            with self.subTest(arm=arm):
                record = self.checked(arm + "-wire.json")
                self.assertEqual(record["application"], read_json(FOLDER / (arm + "-results.json"))["application"])
                self.assertEqual(record["result"], dict(kind="passed",
                                                        shapes={NORTH: [reservation], SOUTH: [release, reservation]}))

    def test_partial_match_is_caught(self):
        """The deliberate defect must admit the split order, not merely fail to start."""
        report = self.checked("challenge.json")
        self.assertEqual(report["parent"], read_json(FOLDER / "conventional-results.json")["application"])
        self.assertNotEqual(report["application"], report["parent"])
        self.assertEqual(report["offline"], read_json(FOLDER / "cohesive-results.json")["application"])
        self.assertEqual(report["providers"], [NORTH, SOUTH])
        self.assertEqual(report["partial"]["kind"], "behavioral")
        self.assertEqual(report["partial"]["assertion"], "split/denied")
        self.assertEqual(report["partial"]["expected"], [[409, None]] * 4)
        self.assertEqual(report["partial"]["observed"], [[202, None]] * 4)

    def test_status_alone_does_not_count_as_refusal(self):
        """A 409 with a visible pending reservation must fail even without provider traffic."""
        with (patch.object(v1, "simultaneous", return_value=[(409, None)] * 4),
              patch.object(v1, "app", return_value=(200, {"state": "Pending"})),
              self.assertRaises(v1.WrongObservation)):
            checks.refuse("host", {}, {}, "order", "leaked")
