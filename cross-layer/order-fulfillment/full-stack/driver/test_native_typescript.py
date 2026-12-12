"""Audit native fulfillment snapshots and cross-check the pre-existing Durable Task evidence."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from author_typescript import ARMS, CALIBRATION, ROOT, Meter, read_json, seed_for, sha, token_updates
from continue_typescript import restore_patch
from native_typescript import NATIVE, PILOT, task

sys.path.insert(0, str(PILOT))
import recovery


class NativeEvidenceTests(unittest.TestCase):
    """Validate conditions and provenance without launching schedulers or paid author turns."""

    def test_dotnet_pilot(self):
        """Require the same ten schedules and retained admission challenge on both .NET arms."""
        for arm in ("conventional", "cohesive"):
            evidence = ROOT / "durability/pilot" / arm / "evidence"
            cases = read_json(evidence / "recovery.json")
            self.assertEqual(set(cases), set(recovery.protocol.POINTS))
            self.assertTrue(all(case["passed"] for case in cases.values()))
            capacity = read_json(evidence / "capacity.json")["conditions"][arm]
            self.assertEqual(capacity["distinctAdmissions"], 1000)
            self.assertTrue(capacity["restartCapacityReplayConflict"])
            baseline = read_json(evidence / "g0.json")
            self.assertTrue(baseline["passed"])
            self.assertEqual(baseline["checksPerCondition"], 52)

    def test_native_inputs(self):
        """Apply each authored patch to the package-only overlay and replay its charged usage."""
        settings = set()
        for arm in ARMS:
            folder = NATIVE / arm / "run"
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "work"
                shutil.copytree(ROOT / "conditions" / arm, work,
                                ignore=shutil.ignore_patterns("node_modules", "dist"))
                for name in ("package.json", "package-lock.json"):
                    shutil.copyfile(folder.parent / name, work / name)
                restore_patch(work, folder)
                dispatch = read_json(folder / "dispatch.json")
                self.assertEqual(dispatch["arm"], arm)
                self.assertTrue(dispatch["packet"].startswith(CALIBRATION.prompt(task(arm))))
                self.assertEqual(bool(dispatch.get("temporalImage")), arm == "conventional-typescript")
                self.assertEqual(dispatch["databaseSha256"], seed_for("conventional")[1])
                self.assertEqual(dispatch["tokens"], CALIBRATION.limit)
                settings.add(tuple(dispatch[key] for key in ("model", "controller", "seconds",
                                   "execServerSha256", "tokenPolicy")))
                meter = Meter(CALIBRATION)
                for update in token_updates(folder / "events.jsonl.gz"):
                    meter.update(*update)
                session = read_json(folder / "session.json")
                self.assertEqual(meter.summary(), session["budget"])
                self.assertEqual(meter.usage, session["usage"])
                self.assertEqual(sha(folder / "database.dump"), read_json(folder / "checkpoint.json")["databaseSha256"])
                grade = read_json(folder / "grade.json")
                if grade["kind"] in ("passed", "behavior"):
                    self.assertEqual([case["point"] for case in grade["cases"]],
                                     [*recovery.protocol.POINTS, "capacity"])
                    self.assertEqual(grade["kind"] == "passed", all(c["kind"] == "passed" for c in grade["cases"]))
        self.assertEqual(len(settings), 1)

    def test_engine_observations(self):
        """Require real workflow history in each passing no-crash control."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                folder = NATIVE / arm
                grade = read_json(folder / "run/grade.json")
                control = grade["cases"][0]
                self.assertEqual(control["point"], "none")
                observed = control["scheduler"]
                if arm == "conventional-typescript":
                    self.assertIn("fulfillOrder", observed["workflows"])
                    self.assertGreater(observed["executions"], 0)
                else:
                    messages = observed["messages"]
                    self.assertTrue({"activity", "run"}.issubset({row["tag"] for row in messages}))
                lock = read_json(folder / "lock-probe.json")
                self.assertEqual(lock["patchSha256"], sha(folder / "run/submission.patch"))
                self.assertEqual(lock["beforeKill"], dict(status="Submitted", available=2, reservations=0))
                self.assertEqual(lock["afterRestart"], dict(status="Submitted", available=2, reservations=1))
                expected = [200, dict(status="Submitted", outcome="ReservedAndSubmitted")]
                self.assertEqual(lock["originalResult"], expected)
                self.assertEqual(lock["controlAfterRestart"], expected)
