"""Check preference controls, provider privacy and application identity without staging a host."""

import unittest
from unittest.mock import patch

from qualify_routing import HERE, INTENT, NORTH, SOUTH, read_json, sha, v1
from preferences import verify_preferences as preferences
from race.verify_race import ROUNDS

FOLDER = HERE / "preferences"
PARENTS = {
    "conventional": "conventional-results.json",
    "cohesive": "subjects/results.json",
    "alchemy": "alchemy-recovery/results.json",
}


class PreferenceTests(unittest.TestCase):
    """Tie both recovery grades to the original application and require real routing failures."""

    def check_inputs(self, report):
        """Detect any change to a pinned executable input."""
        for name, expected in report["inputs"].items():
            self.assertEqual(sha(FOLDER / name), expected, name)

    def test_forged_fields_are_sent_but_do_not_select_the_expected_ledger(self):
        """Keep attacker-chosen body fields separate from the independent account argument."""
        expected = {NORTH: [], SOUTH: []}
        row = ["request", "order", INTENT["sku"], INTENT["quantity"], "receipt"]
        with (patch.object(v1, "race") as send,
              patch.object(preferences.p1, "committed", return_value=row) as commit,
              patch.object(preferences.p1, "audit")):
            preferences.admit("host", {NORTH: "original"}, expected, "order", NORTH, "forged",
                              provider=SOUTH, customerId="blue")
        send.assert_called_once_with("host", "/orders/order/partner-reservation",
                                     dict(INTENT, provider=SOUTH, customerId="blue"))
        self.assertEqual(commit.call_args.args[1], "original")
        self.assertEqual(expected, {NORTH: [row], SOUTH: []})

    def test_reference_grades(self):
        """Reconcile the two inherited reservations, nine fresh orders and all retained races."""
        for arm, source in PARENTS.items():
            with self.subTest(arm=arm):
                report = read_json(FOLDER / (arm + "-results.json"))
                self.check_inputs(report)
                parent = read_json(HERE / "compensation" / source)
                self.assertEqual(report["arm"], arm)
                self.assertEqual(report["parent"], parent["application"])
                self.assertNotEqual(report["application"], parent["application"])
                self.assertEqual(report["handoff"], parent["handoff"])
                self.assertEqual(report["control"], dict(kind="behavioral", assertion="preferred/wrong-provider",
                                                         expected=2, observed=3))
                result = report["preferences"]
                self.assertEqual(result["kind"], "passed")
                self.assertEqual(result["orders"], 9)
                self.assertEqual(result["commitments"], {NORTH: 8, SOUTH: 3})
                self.assertEqual(result["release"], SOUTH)
                retained = report["retained"]
                self.assertEqual(retained["kind"], "passed")
                self.assertEqual(retained["p1"]["kind"], "passed")
                self.assertEqual(retained["lostReplies"], ["reserve", "release"])
                self.assertEqual(sum(retained["races"].values()), ROUNDS)
                self.assertEqual(retained["releases"], {NORTH: 1 + retained["races"]["reserve"], SOUTH: 1})

    def test_unrestricted_control_and_effects(self):
        """Require an unauthorized commitment in the mutant and both offline model projections."""
        result = read_json(FOLDER / "challenge.json")
        self.check_inputs(result)
        self.assertEqual(result["parent"], read_json(FOLDER / "conventional-results.json")["application"])
        self.assertNotEqual(result["parent"], result["application"])
        self.assertEqual(result["unrestricted"], dict(kind="behavioral", assertion="restricted/wrong-provider",
                                                     expected=1, observed=2))
        self.assertEqual(result["offline"], read_json(FOLDER / "cohesive-results.json")["application"])
        self.assertEqual(result["providers"], [NORTH, SOUTH])

    def test_customer_data_stays_local(self):
        """Compare exact observed POST fields on the same application as the behavior grade."""
        reservation = ["/reservations", ["orderId", "quantity", "sku"]]
        release = ["/releases", ["orderId", "reservationReference"]]
        for arm in PARENTS:
            with self.subTest(arm=arm):
                record = read_json(FOLDER / (arm + "-wire.json"))
                self.check_inputs(record)
                self.assertEqual(record["application"], read_json(FOLDER / (arm + "-results.json"))["application"])
                self.assertEqual(record["result"], dict(kind="passed",
                                                        shapes={NORTH: [reservation], SOUTH: [release, reservation]}))
