"""Verify native execution observations and their links to frozen application submissions."""
from unittest.mock import patch
import unittest

from native_history import (
    ARMS, DURABLE_TASK_ARMS, REPORT, archive, audit, classify, compliance, read_json, sha, temporal_runs,
)


def workflow(*ids, status="Completed"):
    """Represent repeated invocations of the same activity handler under one orchestration."""
    return dict(workflow="example", status=status,
                activities=[dict(id=i, name="handler", completed=True) for i in ids])


class NativeHistoryTests(unittest.TestCase):
    """Guard the diagnostic against misleading counts and mixing histories."""

    def test_controls(self):
        """A completed workflow alone, one request, and multiple requests are distinct."""
        self.assertEqual(classify([]), "no-workflow")
        self.assertEqual(classify([workflow()]), "workflow-only")
        self.assertEqual(classify([workflow(1, 1)]), "single-activity")
        self.assertEqual(classify([workflow(0, 1)]), "separate-activities")

    def test_compliance(self):
        """Both paths must qualify, and a missing observation is never a behavioral failure."""
        for kind in ("build", "setup", "unsupported"):
            self.assertEqual(compliance(dict(kind=kind)), "unverified")
        cases = dict(fulfillment=dict(kind="separate-activities"))
        self.assertEqual(compliance(dict(cases=cases)), "unverified")
        for outcome in ("ambiguous", "incomplete", "no-workflow", "setup", "behavior"):
            cases["compensation"] = dict(kind=outcome)
            self.assertEqual(compliance(dict(cases=cases)), "unverified")
        for outcome in ("workflow-only", "single-activity"):
            cases["compensation"] = dict(kind=outcome)
            self.assertEqual(compliance(dict(cases=cases)), "failed")
        cases["compensation"] = dict(kind="separate-activities")
        self.assertEqual(compliance(dict(cases=cases)), "passed")

    def test_committed_effects(self):
        """Reject publication-only, atomic net-zero and repeated refunds regardless of activity names."""
        success = dict(kind="separate-activities", inventoryChanges=[[5, 2, 1]])
        rejection = dict(kind="separate-activities")
        result = dict(protocol="committed-effects-v2", cases=dict(fulfillment=success, compensation=rejection))
        self.assertEqual(compliance(result), "unverified")
        for changes in ([], [[5, 2, 1]], [[5, 2, 1], [2, 5, 1]], [[5, 4, 1], [4, 5, 2]],
                        [[5, 2, 1], [2, 5, 2]] * 2):
            rejection["inventoryChanges"] = changes
            self.assertEqual(compliance(result), "failed")
        rejection["inventoryChanges"] = [[5, 2, 1], [2, 5, 2]]
        self.assertEqual(compliance(result), "passed")
        rejection["kind"] = "single-activity"
        self.assertEqual(compliance(result), "failed")
        rejection["kind"] = "separate-activities"
        success["inventoryChanges"] = []
        self.assertEqual(compliance(result), "failed")

    def test_audit_setup(self):
        """Infrastructure errors preserve both the setup detail and the unverified verdict."""
        dispatch = dict(arm="effect", databaseSha256="digest")
        with patch("native_history.probe", side_effect=RuntimeError("offline")) as probe:
            result = audit("work", dispatch, REPORT)
        probe.assert_called_once_with("work", dispatch, REPORT / "evidence/effect/database.dump", "digest")
        self.assertEqual(result, dict(kind="setup", detail="offline", compliance="unverified"))

    def test_sibling_workflows(self):
        """An admission workflow is allowed, but one activity in each of two runs cannot pass."""
        self.assertEqual(classify([workflow(), workflow(0, 1)]), "separate-activities")
        self.assertEqual(classify([workflow(1), workflow(2)]), "ambiguous")

    def test_incomplete(self):
        """Neither a running workflow nor unmatched scheduling events establish completion."""
        self.assertEqual(classify([workflow(1, 2, status="Running")]), "incomplete")
        run = workflow(1, 2)
        run["activities"][1]["completed"] = False
        self.assertEqual(classify([run]), "incomplete")

    def test_temporal_join(self):
        """Unrelated completion IDs cannot satisfy an outstanding scheduled activity."""
        with patch("native_history.subprocess.check_output") as cli:
            cli.side_effect = [
                '[{"execution":{"workflowId":"one","runId":"two"},"type":{"name":"order"},'
                '"status":"WORKFLOW_EXECUTION_STATUS_COMPLETED"}]',
                '{"events":[{"eventId":"1","activityTaskScheduledEventAttributes":{"activityType":{"name":"a"}}},'
                '{"eventId":"3","activityTaskScheduledEventAttributes":{"activityType":{"name":"b"}}},'
                '{"activityTaskCompletedEventAttributes":{"scheduledEventId":"1"}},'
                '{"activityTaskCompletedEventAttributes":{"scheduledEventId":"2"}}]}',
            ]
            runs = temporal_runs("server")
        self.assertEqual([a["completed"] for a in runs[0]["activities"]], [True, False])
        self.assertEqual(classify(runs), "incomplete")

    def test_archive(self):
        """Recompute both case labels and verify command outcomes and committed business state."""
        for provider in ("gpt", "claude"):
            for arm in (*DURABLE_TASK_ARMS, *ARMS):
                with self.subTest(provider=provider, arm=arm):
                    source = archive(provider, arm)
                    report = read_json(REPORT / provider / f"{arm}.json")
                    self.assertEqual(report["dispatchSha256"], sha(source / "dispatch.json"))
                    self.assertEqual(report["patchSha256"], sha(source / "submission.patch"))
                    negative = provider == "claude" and arm == "effect"
                    self.assertEqual(report["kind"], "workflow-only" if negative else "separate-activities")
                    self.assertEqual(compliance(report), "failed" if negative else "passed")
                    self.assertEqual(set(report["cases"]), {"fulfillment", "compensation"})
                    for name, case in report["cases"].items():
                        self.assertEqual(case["baseline"], [])
                        self.assertEqual(classify(case["runs"]), case["kind"])
                        self.assertEqual(case["kind"], report["kind"])
                        rejected = name == "compensation"
                        self.assertEqual(case["completion"], [200, {
                            "status": "Rejected" if rejected else "Submitted",
                            "outcome": "OrderRejected" if rejected else "ReservedAndSubmitted",
                        }])
                        self.assertEqual(case["ledger"], dict(available=5 if rejected else 2, status="Submitted",
                                                              rows=[] if rejected else [["a", "stock", 3]]))
