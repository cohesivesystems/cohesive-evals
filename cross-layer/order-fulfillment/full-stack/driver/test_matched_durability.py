"""Reconcile native author budgets and successive-crash observations without invoking models."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from author_typescript import Meter, token_updates
from matched_durability import ARMS, DOTNET_ARMS, DURABLE, PILOT, POLICY, ROOT, dotnet_inputs, files, packet, read_json, sha

sys.path.insert(0, str(PILOT))
import recovery


class MatchedTests(unittest.TestCase):
    """Check the five independent starting points and their frozen, possibly incomplete, turns."""

    def test_dispatch(self):
        """All arms must use the same budget, model and controller with no shared solution."""
        settings = set()
        for arm in [*ARMS, *DOTNET_ARMS]:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                folder = DURABLE / "matched-01" / arm
                dispatch = read_json(folder / "dispatch.json")
                self.assertEqual(dispatch["arm"], arm)
                self.assertTrue(dispatch["packet"].startswith(POLICY.prompt(packet(arm))))
                self.assertEqual(dispatch["tokens"], POLICY.limit)
                self.assertEqual(dispatch["tokenPolicy"], POLICY.name)
                settings.add((dispatch["model"], dispatch["controller"], dispatch["seconds"]))
                work = Path(tmp) / "work"
                if arm in DOTNET_ARMS:
                    # Reconstruct public inputs without requiring a local NuGet cache.
                    with patch("matched_durability.stage_packages"):
                        dotnet_inputs(arm, work)
                else:
                    shutil.copytree(ROOT / "conditions" / arm, work,
                                    ignore=shutil.ignore_patterns("node_modules", "dist"))
                    for name in ("package.json", "package-lock.json"):
                        shutil.copyfile(PILOT / "native" / arm / name, work / name)
                self.assertEqual(files(work), {name: digest for name, digest in dispatch["source"].items()
                                               if not name.startswith("packages/")})
                delta = folder / "submission.patch"
                if delta.stat().st_size:
                    subprocess.run(["git", "apply", str(delta)], cwd=work, check=True)
                session = read_json(folder / "session.json")
                meter = Meter(POLICY)
                for update in token_updates(folder / "events.jsonl.gz"):
                    meter.update(*update)
                self.assertEqual(meter.usage, session["usage"])
                self.assertEqual(meter.summary(), session["budget"])
                self.assertEqual(sha(folder / "database.dump"), read_json(folder / "checkpoint.json")["databaseSha256"])
                grade = read_json(folder / "grade.json")
                if grade["kind"] in ("passed", "behavior"):
                    self.assertEqual([case["point"] for case in grade["cases"]],
                                     [*recovery.protocol.POINTS, "capacity"])
                    self.assertEqual(grade["kind"] == "passed", all(case["kind"] == "passed" for case in grade["cases"]))
                else:
                    self.assertIn(grade["kind"], {"build", "startup", "setup", "migration", "seed"})
        self.assertEqual(len(settings), 1)

    def test_successive(self):
        """The second operation must retain the first reservation and consume the remaining stock."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                evidence = read_json(PILOT / "successive" / f"{arm}.json")
                self.assertEqual(evidence["patchSha256"], sha(PILOT / "native" / arm / "run/submission.patch"))
                first, second = evidence["cases"]
                self.assertEqual(first["before"]["rows"], [])
                self.assertEqual(second["before"]["rows"], [["a", "stock", 3]])
                self.assertEqual(second["after"]["rows"], [["a", "stock", 3], ["b", "stock", 2]])
                self.assertEqual(second["after"]["available"], 0)
                for case in (first, second):
                    self.assertLessEqual(case["recoverySeconds"], 120)
                    self.assertEqual(case["result"], [200, dict(status="Submitted", outcome="ReservedAndSubmitted")])

    def test_native_history(self):
        """The independent control must show workflow execution on the prescribed TS service."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                grade = read_json(DURABLE / "matched-01" / arm / "grade.json")
                control = grade["cases"][0]
                self.assertEqual(control["point"], "none")
                engine = control["scheduler"]
                if arm == "conventional-typescript":
                    self.assertIn("fulfillmentWorkflow", engine["workflows"])
                    self.assertGreaterEqual(engine["executions"], 1)
                else:
                    tags = {message["tag"] for message in engine["messages"]}
                    self.assertTrue({"activity", "run"}.issubset(tags))
