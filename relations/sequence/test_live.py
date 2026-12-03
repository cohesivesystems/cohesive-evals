"""Exercise campaign order, admission and carry-forward with synthetic evidence."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from cohesive_evals.evidence import dump, sha
from . import live


def audit_text(accepted):
    """Generate a bounded review fixture including a wrapped item and a provisional section."""
    flag = "x" if accepted else " "
    items = [f"- [{flag}] {item}" for item in live.AUDIT_ITEMS]
    items[2] = items[2].replace("the Cohesive", "the\n  Cohesive")
    return "\n".join(["### Independent review gate", "", *items, "", "### Provisional review",
                      "", *[f"- [x] {item}" for item in live.AUDIT_ITEMS], ""])


class CampaignTests(unittest.TestCase):
    """Verify protocol and evidence rules without opening Docker or a model client."""

    def test_paired_order_and_control(self):
        """Keep the original fixed pair counts and separate controls from carried chains."""
        for phase, repetitions, slots in (("calibration", 2, 4), ("pilot", 5, 10),
                                          ("independent", 2, 28), ("carried-forward", 2, 24)):
            with self.subTest(phase=phase):
                planned = live.schedule(phase, 91, repetitions)
                self.assertEqual(len(planned), slots)
                self.assertEqual(planned, live.schedule(phase, 91, repetitions))
                self.assertEqual(slots, len({item["id"] for item in planned}))
                for a, b in zip(planned[::2], planned[1::2], strict=True):
                    self.assertEqual(set(live.CONDITIONS), {a["condition"], b["condition"]})
                    self.assertEqual((a["pair"], a["step"], a["control"]), (b["pair"], b["step"], b["control"]))
                    self.assertFalse(a["control"] and phase != "independent")
        with self.assertRaisesRegex(ValueError, "requires 5 pairs"):
            live.schedule("pilot", 11, 4)

    def test_provisional_review_fails_admission(self):
        """Ignore checked provisional items, and refuse launch before profile or credential inspection."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            audit = root / "audit.md"
            plan = root / "plan.json"
            dump(plan, {"artifacts": {}})
            audit.write_text(audit_text(False))
            self.assertFalse(live.review_complete(audit.read_text()))
            with patch.object(live, "AUDIT", audit), self.assertRaisesRegex(ValueError, "independent baseline sign-off"):
                live.admit(plan, sha(plan), None)
        self.assertTrue(live.review_complete(audit_text(True)))

    def test_ceiling_floor_and_invalid(self):
        """A homogeneous gate pauses the pilot, and an invalid trial cannot calibrate."""
        conditions = ["conventional", "cohesive"] * 2
        trials = [{"condition": condition, "outcome": "complete"} for condition in conditions]
        self.assertEqual(live.calibration_outcome(trials), "ceiling")
        for trial in trials:
            trial["outcome"] = "incomplete"
        self.assertEqual(live.calibration_outcome(trials), "floor")
        trials[-1]["outcome"] = "complete"
        self.assertEqual(live.calibration_outcome(trials), "mixed")
        trials[-1]["outcome"] = "invalid"
        self.assertEqual(live.calibration_outcome(trials), "invalid")

    def test_pilot_calibration_bundle_is_bound_to_raw_evidence(self):
        """Accept mixed results with intact receipts, then reject the same receipts after a grade changes."""
        artifacts = {"profile": {"model": "mock-profile"}}
        slots = live.schedule("calibration", 1, 2)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan = root / "plan.json"
            dump(plan, {"phase": "calibration", "seed": 1, "artifacts": artifacts, "slots": slots})
            trials = []
            for index, slot in enumerate(slots):
                folder = root / f"{slot['id']}-attempt-01"
                (folder / "submission").mkdir(parents=True)
                (folder / "scoring/reports/grade").mkdir(parents=True)
                agent = folder / "submission/agent.json"
                grade = folder / "scoring/reports/grade/grade.json"
                outcome = "complete" if index == 0 else "incomplete"
                dump(agent, {"mode": "live", "status": "valid", "profile": artifacts["profile"],
                             "workspace": {"condition": slot["condition"], "step": 1}})
                dump(grade, {"validity": "valid", "condition": slot["condition"], "step": 1, "outcome": outcome})
                trials.append({**slot, "outcome": outcome, "attempts": [
                    {"outcome": outcome, "agentSha256": sha(agent), "gradeSha256": sha(grade)}]})
            receipt = root / "batch.json"
            dump(receipt, {"phase": "calibration", "status": "complete", "endedAt": "2026-12-02T12:00:00+00:00",
                           "mode": "live", "planSha256": sha(plan), "artifacts": artifacts, "trials": trials})
            live.require_calibrated(receipt, {"artifacts": artifacts})
            dump(grade, {"outcome": "complete"})
            with self.assertRaisesRegex(ValueError, "differs from its receipt"):
                live.require_calibrated(receipt, {"artifacts": artifacts})

    def test_carry_keeps_incomplete_and_marks_missing_predecessor(self):
        """Carry submitted changes after valid failures, but stop a chain when the submission is invalid."""
        plan = {"phase": "carried-forward", "slots": live.schedule("carried-forward", 5, 1)[:6],
                "invalidRetries": 0, "artifacts": {}}
        calls = []

        def attempt(plan, slot, path, parent, transport, deadline):
            """Pretend stage 2 loses its conventional submission."""
            calls.append((slot, parent))
            outcome = "invalid" if slot["condition"] == "conventional" and slot["step"] == 2 else "incomplete"
            return {"outcome": outcome, "submission": str(path / "submission")}

        with TemporaryDirectory() as directory:
            raw = json.dumps(plan).encode()
            output = Path(directory) / "batch"
            with patch.object(live, "one_attempt", attempt):
                self.assertEqual(2, live.run_campaign(plan, raw, "test", output, Mock()))
            report = json.loads((output / "batch.json").read_text())
            self.assertEqual(raw, (output / "plan.json").read_bytes())
        self.assertEqual([None, None], [parent for _, parent in calls[:2]])
        for slot, parent in calls[2:]:
            self.assertIn(f"{slot['step'] - 1}-{slot['condition']}", str(parent))
        self.assertEqual("prerequisiteUnavailable", next(
            trial["outcome"] for trial in report["trials"] if trial["id"] == "01-3-conventional"))

    def test_pilot_refuses_attempts_after_deadline(self):
        """Ignore unstarted slots once the predeclared 24-hour window has elapsed."""
        plan = {"phase": "pilot", "slots": live.schedule("pilot", 3, 5), "invalidRetries": 1, "artifacts": {}}
        start = datetime(2026, 12, 2, tzinfo=timezone.utc)
        expired = start + timedelta(hours=24)
        with TemporaryDirectory() as directory:
            output = Path(directory) / "batch"
            with patch.object(live, "now", side_effect=[start] + [expired] * 11), patch.object(live, "one_attempt") as run:
                self.assertEqual(2, live.run_campaign(plan, b"{}", "test", output, Mock()))
            run.assert_not_called()
            trials = json.loads((output / "batch.json").read_text())["trials"]
            self.assertEqual(10, len(trials))
            self.assertTrue(all(trial["reason"] == "batch start window expired" for trial in trials))
