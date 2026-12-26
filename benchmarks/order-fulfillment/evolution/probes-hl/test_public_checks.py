"""Public command and response regressions on historical packets, without a database."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import qualify as hl


class PublicChecks(unittest.TestCase):
    """Check what is delivered, with independent public expectations."""

    @classmethod
    def setUpClass(cls):
        """Stage real packets once, keeping all working files disposable."""
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name) / "preview"
        hl.preview(cls.root, hl.PROFILES, ["conventional"])

    def packet(self, profile):
        """Locate the selected starter, never a patched reference."""
        return self.root / (profile + "-conventional") / "work"

    def client(self, profile):
        """Construct the staged test client with a mocked HTTP boundary."""
        file = self.packet(profile) / "tests/contract_tests.py"
        return hl.harness.load("visible_" + profile, file).Client("unused")

    def seed(self, profile, *options):
        """Use the documented seed entrypoint with no checkout imports."""
        result = subprocess.check_output(
            [sys.executable, "-B", "tests/contract_tests.py", *options, "--seed"],
            cwd=self.packet(profile), env={}, timeout=20)
        return json.loads(result)

    def test_conflicts_require_status_and_code_only(self):
        """Tolerate descriptive metadata without relaxing closed error bodies."""
        client = self.client("G3H")
        for code in ("OrderOnHold", "OrderCancelled", "RequestIdentityConflict"):
            expected = {"code": code}
            with patch.object(client, "request", return_value=(409, dict(expected, message="detail"))):
                client.expect(code, "POST", "/orders/a/submit", 409, expected=expected)
            for response in [(400, expected), (409, {}), (409, {"code": "other"}), (409, code)]:
                with patch.object(client, "request", return_value=response), self.assertRaises(AssertionError):
                    client.expect(code, "POST", "/orders/a/submit", 409, expected=expected)
        error = {"code": "ReadResultTooLarge"}
        with patch.object(client, "request", return_value=(422, dict(error, extra=1))), self.assertRaises(AssertionError):
            client.expect("closed", "GET", "/orders/a/details", 422, expected=error)

    def test_success_summaries_remain_closed_and_typed(self):
        """Require the Boolean on every successful L summary and forbid it on H."""
        for age in ("G0", "G3"):
            review, hold = self.client(age + "L"), self.client(age + "H")
            for command in (["submit", "cancel"] if age == "G3" else ["submit"]):
                path = "/orders/a/" + command
                summary = dict(id="a", status="Submitted" if command == "submit" else "Cancelled")
                augmented = dict(summary, reviewMarked=False)
                with patch.object(review, "request", return_value=(200, augmented)):
                    review.expect(command, "POST", path, 200, expected=summary)
                for wrong in (summary, dict(augmented, extra=0), dict(summary, reviewMarked=0),
                              dict(summary, reviewMarked=True), dict(summary, reviewMarked=None)):
                    with patch.object(review, "request", return_value=(200, wrong)), self.assertRaises(AssertionError):
                        review.expect(command, "POST", path, 200, expected=summary)
                with patch.object(hold, "request", return_value=(200, augmented)), self.assertRaises(AssertionError):
                    hold.expect(command, "POST", path, 200, expected=summary)

    def test_marker_budget_and_inherited_seed(self):
        """Rebuild each ASCII wire payload from the public seed, independently of its generator."""
        for age in ("G0", "G3"):
            profile = age + "L"
            for inherited in (True, False):
                seed = self.seed(profile, *(["--inherited"] if inherited else []))
                ids = {row["id"] for row in seed["orders"]}
                self.assertEqual("demo-l" in ids, not inherited)
                self.assertEqual("cancel-visible" in ids, age == "G3")
                self.assertEqual("demo-cancel" in ids, age == "G3" and not inherited)
                inventory = {row["sku"]: row["available"] for row in seed["inventory"]}
                for endpoint in ("details", "availability"):
                    for target in (999999, 1000000, 1000001):
                        order = f"bytes-{endpoint}-{target}"
                        key = "id" if endpoint == "details" else "reservationId"
                        rows = [{key: r["id"], "quantity": r["quantity"], "sku": r["sku"],
                                 "availableStock": inventory[r["sku"]]} for r in seed["reservations"]
                                if r["orderId"] == order]
                        self.assertEqual(len(rows), 1000)
                        response = rows
                        if endpoint == "details":
                            response = dict(id=order, status="Submitted", reservations=rows)
                            if not inherited:
                                response["reviewMarked"] = False
                        self.assertEqual(len(json.dumps(response, separators=(",", ":")).encode()), target)

    def test_packet_instructions_and_scope(self):
        """Keep contract generation intact and expose only active commands and examples."""
        for profile in hl.PROFILES:
            work = self.packet(profile)
            contract = (work / "CONTRACT.md").read_text()
            self.assertIn("--inherited --seed", contract)
            self.assertEqual((work / "tests/e2_interaction.py").exists(), profile == "G3L")
            if profile.endswith("L"):
                self.assertIn("review_examples.py --seed", contract)
                self.assertIn("{id,status,reviewMarked}", contract)
                self.assertEqual("submit and cancel" in contract, profile == "G3L")
                self.assertNotIn("hold_examples", contract)
            else:
                self.assertIn("hold_examples.py --seed", contract)
                self.assertNotIn("reviewMarked", contract)
                self.assertNotIn("review_examples", contract)
