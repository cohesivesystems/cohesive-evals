"""Check the preflight evidence and protect the separation between build, registration and schema."""
import copy
import unittest

from adoption.preflight import qualify
from cohesive_evals.evidence import read_json, sha


class PreflightTests(unittest.TestCase):
    """Use the archived report to exercise the scorer without running Docker."""

    def setUp(self):
        """Load the complete panel once per test so mutations cannot leak."""
        self.report = read_json(qualify.HERE / "evidence.json")
        self.rows = self.report["cases"]

    def test_frozen_panel(self):
        """Check provenance, required controls and every reported observation."""
        self.assertEqual(qualify.MANIFEST, self.report["manifest"])
        self.assertEqual(qualify.HOLDOUTS, self.report["holdouts"])
        self.assertEqual(qualify.PINS["sources"]["database"], self.report["database"])
        self.assertEqual(sha(qualify.HERE / "host.patch"), self.report["host"])
        self.assertEqual(set(qualify.BASE) | set(qualify.HOLDOUTS), set(self.rows))
        self.assertEqual(self.report["assessment"], qualify.assess(self.rows))
        self.assertNotIn("missed", self.report["assessment"].values())
        public = {case: self.rows[case] for case in qualify.BASE}
        self.assertEqual({"claude": "detected", "key-only": "detected", "mapped": "clean", "gpt": "clean"},
                         qualify.assess(public))

    def test_wrong_diagnostic_or_location_fails(self):
        """A generic failure or the wrong column cannot satisfy a named detection."""
        for change in ({"code": "TimeoutException"}, {"name": "payment-processor"}, {"message": "bad SQL"}):
            with self.subTest(change=change):
                rows = copy.deepcopy(self.rows)
                rows["type"]["issues"][0].update(change)
                with self.assertRaises(ValueError):
                    qualify.assess(rows)

    def test_registration_diagnostics_must_name_the_missing_declaration(self):
        """The correct step alone cannot identify an omitted route or service."""
        for case in ("omission", "service"):
            with self.subTest(case=case):
                rows = copy.deepcopy(self.rows)
                rows[case]["issues"][0]["message"] = "Registration failed"
                with self.assertRaises(ValueError):
                    qualify.assess(rows)

    def test_missing_steps_and_false_positives_fail(self):
        """Reject a partial clean report, an extra failure and a substituted build error."""
        for case, replacement in (("mapped", "lease"), ("build", "mapped"), ("schedule", "build")):
            with self.subTest(case=case):
                rows = dict(self.rows, **{case: self.rows[replacement]})
                with self.assertRaises(ValueError):
                    qualify.assess(rows)
        self.rows["gpt"]["passed"].pop()
        with self.assertRaises(ValueError):
            qualify.assess(self.rows)

    def test_miss_is_visible(self):
        """Keep silent acceptance of a planted defect distinct from a clean control."""
        self.rows["lease"] = self.rows["mapped"]
        self.assertEqual("missed", qualify.assess(self.rows)["lease"])
