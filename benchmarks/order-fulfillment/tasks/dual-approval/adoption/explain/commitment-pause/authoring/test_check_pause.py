"""Compare either committed or newly collected preflight evidence with the warehouse contract."""
import os
from pathlib import Path
from unittest import TestCase

from cohesive_evals.evidence import read_json
from check_pause import CASES, DATA, FOLDER, FROZEN, SDK
from sdk_release import checked


class PauseCheckTests(TestCase):
    """Require both a precise diagnosis and independent HTTP evidence on either side of each fix."""

    @classmethod
    def setUpClass(cls):
        """Load all cases together so an omitted or failed run cannot pass as an empty panel."""
        output = Path(os.environ.get("PAUSE_CHECK_OUTPUT", DATA / "evidence"))
        cls.rows = {case: read_json(output / f"{case}.json") for case in CASES}

    def test_inputs(self):
        """Bind each observation and its positive control to the pre-replay source tree."""
        frozen = read_json(checked(FOLDER / "results.json", FROZEN))
        expected = {row["slot"]: row["tree"] for row in frozen}
        expected.update(initialize=expected["1-cli"], handle=expected["2-source"])
        self.assertEqual({case: row["tree"] for case, row in self.rows.items()}, expected)
        self.assertEqual({row["revision"] for row in self.rows.values()}, {SDK["revision"]})

    def expect_checks(self, case, issues=None):
        """Require all three steps exactly once, including successful unrelated probes."""
        issues = issues or {}
        report = self.rows[case]["preflight"]
        self.assertEqual(report["build"], "passed")
        self.assertEqual(report["exit"], 1 if issues else 0)
        checks = report["checks"]
        self.assertCountEqual([item["name"] for item in checks], ["partner", "policy-local", "policy-other"])
        for item in checks:
            code = issues.get(item["name"])
            self.assertEqual(item["status"], "failed" if code else "passed")
            self.assertEqual(item["code"], code)
        return {item["name"]: item["message"] for item in checks}

    def test_second_site(self):
        """Only the other warehouse should lack a row, and initialization must restore admission."""
        messages = self.expect_checks("1-cli", {"policy-other": "postgres.partitionRowMissing"})
        self.assertIn("AddPostgresPartition", messages["policy-other"])
        self.assertEqual(self.rows["1-cli"]["scope"], {
            "kind": "behavioral", "assertion": "reserve.202", "expected": [202, None], "observed": [409, None],
        })
        self.expect_checks("initialize")
        self.assertEqual(self.rows["initialize"]["scope"], {"kind": "passed"})

    def test_approval(self):
        """Strict invocation loses both conflicts. Explicit refusal handling must restore both."""
        messages = self.expect_checks("2-source", {"partner": "processes.unreachableRejection"})
        for detail in ("partner/approve-recovery", "partner-recovery/approve", "TransitionRejection.ReturnOutcome"):
            self.assertIn(detail, messages["partner"])
        self.expect_checks("handle")
        for case in ("2-source", "handle"):
            self.assertEqual(self.rows[case]["scope"], {"kind": "passed"})
        for schedule, assertion in (("pause.approve", "approval.paused"), ("pause.order.approve", "order.pause-first")):
            failure = self.rows["2-source"][schedule]
            self.assertEqual(failure["kind"], "behavioral")
            self.assertEqual(failure["assertion"], assertion)
            self.assertEqual(failure["expected"], [409, None])
            self.assertEqual(failure["observed"][0], 422)
            self.assertEqual(failure["observed"][1]["code"], "services.process.incomplete")
            self.assertEqual(self.rows["handle"][schedule]["kind"], "passed")
        self.assertIs(self.rows["handle"]["pause.order.approve"]["overlap"], True)

    def test_setup_failures(self):
        """Neither a failed migration nor an invalid expression establishes a missing row."""
        for case, code in (("1-source", "42601"), ("2-cli", "expr.result.typeMismatch")):
            self.assertEqual(self.rows[case]["setup"], code)
            self.assertNotIn("scope", self.rows[case])
        self.expect_checks("1-source", {"policy-local": "PostgresException", "policy-other": "PostgresException"})
        report = self.rows["2-cli"]["preflight"]
        self.assertEqual((report["exit"], report["code"], report["checks"]), (2, "check.protocol", "skipped"))
