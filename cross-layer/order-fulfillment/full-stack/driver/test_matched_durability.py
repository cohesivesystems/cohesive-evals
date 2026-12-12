"""Reconcile native author budgets and successive-crash observations without invoking models."""
from contextlib import contextmanager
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
from matched_durability import (
    ARMS, DOTNET, DOTNET_ARMS, DURABLE, OBSERVER_RUNTIME, PILOT, POLICY, ROOT, dotnet_inputs,
    apply_fixed_core, files, observer_packet, packet, prepare_observer, read_json, replay_observer, sha,
)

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
            self.assertIn(grade["kind"], {"build", "startup", "setup", "migration", "seed", "unsupported"})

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

    def test_observer_trial(self):
        """Reconstruct the startup-only change and ensure no hidden observer entered author inputs."""
        folder = DURABLE / "observer-01"
        run = folder / "run"
        prior = read_json(DURABLE / "retention-01/run/dispatch.json")
        trial = read_json(run / "dispatch.json")
        prior["source"].update(read_json(folder / "source.json"))
        prompt = POLICY.prompt(packet("cohesive"))
        self.assertTrue(prior["packet"].startswith(prompt))
        prior["packet"] = POLICY.prompt(observer_packet()) + prior["packet"][len(prompt):]
        self.assertEqual(prior, trial)
        self.assertIn("PostgreSQL may store admission, results", trial["packet"])
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            with patch("matched_durability.stage_packages"):
                dotnet_inputs("cohesive", work, retention=True)
            subprocess.run(["git", "apply", str(folder / "entry.patch")], cwd=work, check=True)
            self.assertEqual(files(work), {k: v for k, v in trial["source"].items()
                                           if not k.startswith(("packages/", "docs/"))})
            self.check_submission(run, work)

    def test_hidden_host(self):
        """Require the same pilot observer on both runs with physical evidence for each interruption."""
        folder = DURABLE / "observer-01"
        with tempfile.TemporaryDirectory() as tmp:
            expected = prepare_observer(Path(tmp))
        inputs = read_json(DURABLE / "retention-01/guided/build-manifest.json")["inputs"]
        self.assertEqual(expected, {k: v for k, v in inputs.items() if k.startswith("tests/Fulfillment.TestHost/")})
        source = read_json(folder / "run/dispatch.json")["source"]
        source.update(read_json(folder / "guided-source.json"))
        guided = {k: v for k, v in source.items() if v and k.startswith("src/")}
        expected_source = {k: v for k, v in inputs.items() if k.startswith("src/")}
        program = "src/Fulfillment.Application/Program.cs"
        self.assertEqual(set(guided), set(expected_source))
        self.assertEqual([k for k in guided if guided[k] != expected_source[k]], [program])
        for name in ("guided.json", "run/grade.json"):
            grade = read_json(folder / name)
            self.assertEqual(grade["observer"], expected)
            self.assertRegex(grade["applicationSha256"], "^[a-f0-9]{64}$")
            self.assertEqual([case["point"] for case in grade["cases"]], [*recovery.protocol.POINTS, "capacity"])
            for case in grade["cases"]:
                if case["point"] not in ("none", "capacity") and case["kind"] == "passed":
                    self.assertIn("barrier", case)

    def test_core_replay(self):
        """Reconstruct the core upgrade and confirm that neither application source nor hooks change."""
        folder = DURABLE / "observer-01/replay"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = prepare_observer(root / "original")
            updated = prepare_observer(root / "updated", core_replay=True)
            self.assertEqual([key for key in updated if original[key] != updated[key]],
                             ["tests/Fulfillment.TestHost/packages.lock.json"])
            work = root / "work"
            with patch("matched_durability.stage_packages"):
                dotnet_inputs("cohesive", work, retention=True)
            baseline = files(work)

            @contextmanager
            def verify_overlay(candidate, **kwargs):
                """Check changed paths in the disposable tree before its removal."""
                changed = {key for key, digest in files(candidate).items() if baseline.get(key) != digest}
                package, = folder.glob("*.nupkg")
                self.assertEqual(sha(package), "71456bd4849186bbde14544b53024a2c3f43bb6f39136ec9f4d33f0a342d3335")
                self.assertEqual(changed, {f"packages/{package.name}", "src/Fulfillment.Application/packages.lock.json",
                                           "src/Fulfillment.Application/Fulfillment.Application.csproj"})

                # Stop at the container boundary, after the real grader has consumed the overlay.
                yield "unused", subprocess.CompletedProcess([], 1, "test build", "")

            checkpoint = root / "evidence/cohesive/checkpoint.json"
            checkpoint.parent.mkdir(parents=True)
            checkpoint.write_text('{"databaseSha256":"unused"}')
            with patch("matched_durability.compiled_host", side_effect=verify_overlay):
                result = replay_observer(work, root, core_replay=True)
            self.assertEqual(result, {"kind": "build", "detail": "test build"})
            self.assertEqual(files(work), baseline)
        for name in ("author", "guided"):
            grade = read_json(folder / f"{name}.json")
            self.assertEqual(grade["observer"], updated)
            self.assertEqual([case["point"] for case in grade["cases"]], [*recovery.protocol.POINTS, "capacity"])
            self.assertTrue(all(case["kind"] == "passed" for case in grade["cases"]))

    def test_fixed_core_authors(self):
        """Both fresh trials get the same packet, dependency fix and original observer entry point."""
        folder = DURABLE / "observer-02"
        prior = DURABLE / "observer-01"
        expected = read_json(prior / "run/dispatch.json")
        source = expected["source"]
        package, = (prior / "replay").glob("*.nupkg")
        old, = (key for key in source if key.startswith("packages/Cohesive.0."))
        del source[old]
        del source[f"docs/{Path(old).stem}.md"]
        delta = read_json(folder / "source.json")
        self.assertEqual(delta[f"packages/{package.name}"], sha(package))
        source.update(delta)
        with zipfile.ZipFile(package) as archive:
            source[f"docs/{package.stem}.md"] = hashlib.sha256(archive.read("README.md")).hexdigest()
        observer = read_json(prior / "replay/author.json")["observer"]
        for name in ("a", "b"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                run = folder / name
                self.assertEqual(read_json(run / "dispatch.json"), expected)
                work = Path(tmp) / "work"
                with patch("matched_durability.stage_packages"):
                    dotnet_inputs("cohesive", work, retention=True)
                subprocess.run(["git", "apply", str(prior / "entry.patch")], cwd=work, check=True)
                apply_fixed_core(work)
                self.assertEqual(files(work), {k: v for k, v in source.items()
                                               if not k.startswith(("packages/", "docs/")) or k in delta})
                self.check_submission(run, work)
                grade = read_json(run / "grade.json")
                if grade["kind"] in ("passed", "behavior"):
                    self.assertEqual(grade["observer"], observer)
                    self.assertRegex(grade["applicationSha256"], "^[a-f0-9]{64}$")

    def test_quota_invocation(self):
        """Tie the supplemental suite run to the frozen B patch and retain the runner mismatch."""
        folder = DURABLE / "observer-02"
        supplemental = read_json(folder / "b-quota.json")
        self.assertEqual(supplemental["patchSha256"], sha(folder / "b/submission.patch"))
        self.assertEqual(supplemental["command"][-1], "--quota")
        self.assertEqual(supplemental["exitCode"], 0)
        standard = read_json(folder / "b/tests.json")
        self.assertEqual(standard["kind"], "failed")
        self.assertIn("Usage: Fulfillment.RecoveryTests", standard["output"])

    def test_duplicate_repeats(self):
        """Verify that both dependency pins exercised five concurrent requests on both applications."""
        folder = DURABLE / "observer-01"
        for path in (folder, folder / "replay"):
            attempts = read_json(path / "capacity-repeats.json")
            self.assertEqual([run["application"] for run in attempts], ["guided", "author", "guided"])
            for run in attempts:
                case, = run["grade"]["cases"]
                self.assertEqual(len(case["initialStatuses"]), 5)
                if path == folder:
                    self.assertIn(500, case["initialStatuses"])
                    self.assertEqual(case["kind"], "behavior")
                else:
                    self.assertEqual(case["initialStatuses"], [202] * 5)
                    self.assertEqual(case["distinct"], 1000)
                    self.assertEqual(case["kind"], "passed")

    def test_external_restart(self):
        """Only the first interrupted launch can run the separate observer assembly."""
        receipt = dict(operationId="x", resultUrl="/fulfillment/results/x")
        completion = [200, {"status": "Submitted"}]
        evidence = dict(point="after-submit", receipt=receipt, completion=completion, physical={})
        with (patch.object(recovery, "serve") as serve, patch.object(recovery, "Client") as client,
              patch.object(recovery, "barrier"), patch.object(recovery, "kill"),
              patch.object(recovery, "verify_completion"), patch.object(recovery, "ledger", return_value={}),
              patch.object(recovery, "get", return_value=completion)):
            client.return_value.post.return_value = (202, receipt)
            recovery.scenario("host", "db", evidence, base=DOTNET, instrumented=OBSERVER_RUNTIME)
        initial, recovered, repeated = [call.kwargs["runtime"] for call in serve.call_args_list]
        self.assertEqual(initial.program[-2:], OBSERVER_RUNTIME.program)
        self.assertEqual(recovered, DOTNET)
        self.assertEqual(repeated, DOTNET)

    def test_unobserved_boundary(self):
        """Missing observer evidence is distinct from a participant failing its own hook contract."""
        with patch.object(recovery.protocol, "wait_until", side_effect=AssertionError("deadline")):
            with self.assertRaises(recovery.UnobservedBoundary):
                recovery.barrier("host", "db", "after-submit", "marker", {}, external=True)
            with self.assertRaises(AssertionError):
                recovery.barrier("host", "db", "after-submit", "marker", {})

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
