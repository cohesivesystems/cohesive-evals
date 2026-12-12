"""Reconcile native author budgets and successive-crash observations without invoking models."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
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
                self.check_submission(folder, work)
        self.assertEqual(len(settings), 1)

    def check_submission(self, folder, work):
        """Replay an archived patch and reconcile its metering, database and protocol grades."""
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

    def test_service_retention(self):
        """Only the adapter, embedded guide and locked references may differ from the guide trial."""
        folder = DURABLE / "retention-01"
        run = folder / "run"
        previous = read_json(DURABLE / "discovery-01/run/dispatch.json")
        current = read_json(run / "dispatch.json")
        before = previous.pop("source")
        after = current.pop("source")
        self.assertEqual(previous, current)
        package, = read_json(folder / "dependency-manifest.json")["packages"]
        adapter = folder / package["file"]
        self.assertEqual(sha(adapter), package["sha256"])
        expected = {name: digest for name, digest in before.items()
                    if not name.startswith(("packages/Cohesive.Adapters.DurableTask.", "docs/Cohesive.Adapters.DurableTask."))}
        with zipfile.ZipFile(adapter) as archive:
            expected[f"docs/{adapter.stem}.md"] = hashlib.sha256(archive.read("README.md")).hexdigest()
        expected[f"packages/{adapter.name}"] = sha(adapter)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            with patch("matched_durability.stage_packages"):
                dotnet_inputs("cohesive", work, retention=True)
            for name, digest in files(work).items():
                if name.endswith((".csproj", "packages.lock.json")):
                    expected[name] = digest
                self.assertEqual(digest, expected[name])
            self.assertEqual(after, expected)
            self.assertEqual(read_json(folder / "source.json"),
                             {key: value for key, value in after.items()
                              if not key.startswith("docs/") and before.get(key) != value})
            self.check_submission(run, work)

    def test_guided_retention(self):
        """Require the original test-host hooks and the same build for every scheduler crash."""
        folder = DURABLE / "retention-01/guided"
        manifest = folder / "build-manifest.json"
        inputs = read_json(manifest)["inputs"]
        hooks = DURABLE / "pilot/cohesive/overlay/tests/Fulfillment.TestHost"
        for path in hooks.glob("*.cs"):
            self.assertEqual(inputs[f"tests/Fulfillment.TestHost/{path.name}"], sha(path))
        capacity = read_json(folder / "capacity.json")["conditions"]["cohesive"]
        self.assertEqual(capacity["distinctAdmissions"], 1000)
        self.assertTrue(capacity["restartCapacityReplayConflict"])
        self.assertTrue(capacity["overflowBodyEmptyBeforeAndAfterRestart"])
        for point in recovery.protocol.POINTS:
            report = read_json(folder / f"{point}.json")
            self.assertEqual(report["buildManifests"]["cohesive"], sha(manifest))
            case, = report["cases"]
            self.assertEqual(case["point"], point)
            self.assertTrue(case["passed"])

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


class DiscoveryTests(unittest.TestCase):
    """Verify the one-factor diagnostic separately from the five-way rehearsal."""

    def test_guides_only(self):
        """Require identical dispatch settings, source and database except for package READMEs."""
        folder = DURABLE / "discovery-01"
        original = read_json(DURABLE / "matched-01/cohesive/dispatch.json")
        trial = read_json(folder / "run/dispatch.json")
        before = original.pop("source")
        after = trial.pop("source")
        self.assertEqual(original, trial)
        self.assertEqual(sha(folder / "empty.dump"), trial["databaseSha256"])
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("docs/")}, before)
        expected = {f"docs/{Path(name).stem}.md" for name in before if name.startswith("packages/Cohesive")}
        self.assertEqual(set(after) - set(before), expected)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            with patch("matched_durability.stage_packages"):
                dotnet_inputs("cohesive", work)
            subprocess.run(["git", "apply", str(folder / "run/submission.patch")], cwd=work, check=True)
        self.assertEqual(sha(folder / "run/database.dump"), read_json(folder / "run/checkpoint.json")["databaseSha256"])

    def test_discovery_metering(self):
        """Reconcile each reported pre-edit usage snapshot with projected command events."""
        from budget import token_update
        from cohesive_evals.evidence import trace_events

        folder = DURABLE / "discovery-01"
        observations = read_json(folder / "exposure.json")
        for name, run in (("matched", DURABLE / "matched-01/cohesive"), ("guides", folder / "run")):
            with self.subTest(run=name):
                facts = observations[name]
                meter = Meter(POLICY)
                count = 0
                for event in trace_events(run / "events.jsonl.gz"):
                    update = token_update(event)
                    if update:
                        meter.update(*update)
                    if event.get("params", {}).get("item", {}).get("type") == "commandExecution":
                        count += 1
                        if count == facts["firstApplicationEditCommand"]:
                            self.assertEqual(meter.summary()["charged"], facts["chargedAtLastUpdateBeforeEdit"])
                self.assertGreaterEqual(count, facts["firstApplicationEditCommand"])
                self.assertEqual(meter.summary(), read_json(run / "session.json")["budget"])
