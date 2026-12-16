"""Reconcile native author budgets and successive-crash observations without invoking models."""
from contextlib import contextmanager
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Event
import unittest
import zipfile
from xml.etree import ElementTree
from unittest.mock import patch

from cohesive_evals.harness import claude as claude_author
import native_history
import matched_report
import suite_diagnostics
import efficiency_traces
from author_typescript import Meter, token_updates
from matched_durability import (
    EFFICIENCY, EFFICIENCY_ARMS, compact_inputs, output_policy, TRUSTED, trusted_inputs, observer_lock,
    CONFIGURATIONS, CONCURRENCY, FACTORIAL, configuration_for, install_storage, supplement,
    ARMS, DOTNET, DOTNET_ARMS, DURABLE_TASK_ARMS, DURABLE, EXAMPLE, OBSERVER_RUNTIME, PILOT, POLICIES, POLICY, ROOT, dotnet_inputs,
    TEMPORAL_IMAGE, TEMPORAL_NET, TEST_BUILD, TEST_PROJECT, TEST_RUN, TEST_TIMEOUT, apply_fixed_core, apply_policies,
    dotnet_environment, files, legacy_test_packet, observer_packet, packet,
    prepare_observer, read_json, replay_observer, run_recovery_tests, sha, test_instructions as recovery_instructions,
    evaluate, record, verify_matched_fixture,
)

sys.path.insert(0, str(PILOT))
import recovery


class RecoveryContractTests(unittest.TestCase):
    """Keep the published invocation and isolated grader aligned without running candidate code."""

    def setUp(self):
        """Create a placeholder executable project and intercept container and service calls."""
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project = self.work / TEST_PROJECT
        self.project.parent.mkdir(parents=True)
        self.project.touch()
        self.command = self.enterContext(patch("matched_durability.command"))
        self.database = self.enterContext(patch("matched_durability.carried_database"))
        self.scheduler = self.enterContext(patch("matched_durability.durable_task_scheduler"))

    def grade(self, *, legacy=False):
        """Exercise the production test runner against the placeholder."""
        return run_recovery_tests("host", self.work, self.work, "digest", legacy=legacy)

    def test_declared_commands(self):
        """Build first and pass only the absolute application DLL to the suite."""
        self.command.return_value = subprocess.CompletedProcess([], 0, "passed", "")
        result = self.grade()
        self.assertEqual(result["kind"], "passed")
        build, run = self.command.call_args_list
        text = recovery_instructions()
        self.assertIn(" ".join(build.args[1:]), text)
        self.assertIn(" ".join(run.args[1:-1]) + ' "$PWD/' + DOTNET.program[1] + '"', text)
        self.assertEqual(run.args[-2:], ("--", "/tmp/work/" + DOTNET.program[1]))
        self.assertEqual(run.kwargs["timeout"], TEST_TIMEOUT)
        self.database.assert_called_once_with("host", self.work / "database.dump", "digest")
        self.scheduler.assert_called_once()

    def test_legacy_command(self):
        """Historical submissions keep their combined build and run invocation."""
        self.command.return_value = subprocess.CompletedProcess([], 0, "", "")
        self.grade(legacy=True)
        self.command.assert_called_once_with("host", "dotnet", "run", "--project", TEST_PROJECT,
                                             "--", "/tmp/work/" + DOTNET.program[1], check=False, timeout=300)

    def test_unknown_contract(self):
        """A changed command cannot silently select the historical runner."""
        with self.assertRaises(ValueError):
            legacy_test_packet(recovery_instructions().replace("--no-build", "--other"))

    def test_missing_project_and_failed_build(self):
        """Neither a missing project nor a failed restore can be a failed test assertion."""
        self.project.unlink()
        self.assertEqual(self.grade()["kind"], "ungraded")
        self.command.assert_not_called()
        self.project.touch()
        self.command.return_value = subprocess.CompletedProcess([], 1, "", "NU1101")
        result = self.grade()
        self.assertEqual((result["kind"], result["phase"]), ("build", "test-project"))
        self.command.assert_called_once()
        self.database.assert_not_called()
        self.scheduler.assert_not_called()

    def test_build_timeout(self):
        """Keep a build timeout distinct from expiry inside the executable."""
        self.command.side_effect = subprocess.TimeoutExpired("dotnet", 120)
        self.assertEqual(self.grade(), dict(kind="timeout", phase="test-project", command=TEST_BUILD, seconds=120))
        self.database.assert_not_called()
        self.scheduler.assert_not_called()

    def test_nonzero_and_timeout(self):
        """Preserve a single attempt and distinguish deadline expiry from a nonzero exit."""
        for failure, kind in ((subprocess.CompletedProcess([], 1, "", "rejected"), "failed"),
                              (subprocess.TimeoutExpired("dotnet", TEST_TIMEOUT), "timeout")):
            with self.subTest(kind=kind):
                self.command.reset_mock()
                self.command.side_effect = [subprocess.CompletedProcess([], 0, "", ""), failure]
                self.assertEqual(self.grade()["kind"], kind)
                self.assertEqual(self.command.call_count, 2)


class MatchedTests(unittest.TestCase):
    """Check the five independent starting points and their frozen, possibly incomplete, turns."""

    def test_temporal_dotnet_services(self):
        """Use the Temporal server with the .NET runtime, CLI seed convention and test command."""
        instructions = recovery_instructions(TEMPORAL_NET)
        self.assertNotIn("ConnectionStrings__Scheduler", instructions)
        self.assertIn("TEMPORAL_ADDRESS", instructions)
        self.assertFalse(legacy_test_packet(instructions, TEMPORAL_NET))
        with self.assertRaises(ValueError):
            legacy_test_packet(recovery_instructions(), TEMPORAL_NET)
        dispatch = dict(arm=TEMPORAL_NET, temporalImage=TEMPORAL_IMAGE)
        with (patch("native_history.compiled_host") as build,
              patch("matched_durability.temporal_service") as temporal,
              patch("matched_durability.durable_task_scheduler") as durable):
            native_history.candidate_host(Path("work"), dispatch)
            self.assertEqual(build.call_args.kwargs["environment"], {"TEMPORAL_ADDRESS": "127.0.0.1:7233"})
            self.assertIs(build.call_args.kwargs["runtime"], DOTNET)
            native_history.scheduler_for("participant", dispatch)
            temporal.assert_called_once_with("participant", TEMPORAL_IMAGE)
            durable.assert_not_called()
            self.assertNotIn("TEMPORAL_ADDRESS", dotnet_environment("conventional"))

    def test_temporal_dotnet_archive(self):
        """Replay six C# patches and confirm the previously reported thirty trials are unchanged."""
        root = matched_report.EXTENDED
        rows = matched_report.repeated_contention(extended=True)
        self.assertEqual(rows[:30], read_json(matched_report.REPEATS / "sessions.json"))
        self.assertEqual(len(rows), 36)
        self.assertEqual(rows, read_json(root / "sessions.json"))
        self.assertEqual(matched_report.repeated_table(rows, extended=True), (root / "results.md").read_text())
        for row in rows[30:]:
            folder = DURABLE / row["session"]
            with self.subTest(session=folder), tempfile.TemporaryDirectory() as tmp:
                dispatch = read_json(folder / "dispatch.json")
                self.assertEqual(dispatch["temporalImage"], TEMPORAL_IMAGE)
                self.assertNotIn("Durable Task", dispatch["packet"])
                self.check_starting_files(folder, dispatch, TEMPORAL_NET, Path(tmp) / "work")
                for case in read_json(folder / "native.json").get("cases", {}).values():
                    for run in case.get("runs", []):
                        self.assertTrue(run["status"].startswith("WORKFLOW_EXECUTION_STATUS_"))

    def test_csharp_measurements(self):
        """Recompute all three C# comparisons from frozen patches and metering traces."""
        root = matched_report.EXTENDED / "diagnostics"
        self.assertEqual(suite_diagnostics.report(), (root / "measurements.md").read_text())

    def test_disconnected_selector(self):
        """Reproduce the application-only change and bind each diagnostic to its original suite."""
        root = matched_report.EXTENDED
        for folder in sorted((root / TEMPORAL_NET).iterdir()):
            with self.subTest(turn=folder.name), tempfile.TemporaryDirectory() as tmp:
                record = read_json(root / "diagnostics" / f"{folder.name}.json")
                self.assertEqual(record["dispatchSha256"], sha(folder / "dispatch.json"))
                self.assertEqual(record["patchSha256"], sha(folder / "submission.patch"))
                work = Path(tmp) / "work"
                self.copy_starting_files(TEMPORAL_NET, work)
                subprocess.run(["git", "apply", str(folder / "submission.patch")], cwd=work, check=True)
                before = files(work)
                self.assertEqual(suite_diagnostics.disconnect(work), record["changes"])
                after = files(work)
                self.assertEqual({name for name in before if before[name] != after[name]}, set(record["changes"]))
                for name in record["changes"]:
                    self.assertTrue(name.startswith("src/"))
                with self.assertRaises(ValueError):
                    suite_diagnostics.disconnect(work)
                project = ElementTree.parse(work / TEST_PROJECT)
                for tag in ("ProjectReference", "PackageReference"):
                    self.assertIsNone(project.find(f".//{tag}"))
                source = "\n".join(path.read_text() for path in (work / "tests").rglob("*.cs"))
                for switch in ("EVAL_CRASH_POINT", "EVAL_FAIL_POINT"):
                    self.assertIn(switch, source)
                tests = read_json(folder / "tests.json")
                self.assertEqual(tests["kind"], "passed")
                if folder.name == "claude2":
                    self.assertIn("host exited 134", record["result"]["output"])
                    self.assertIn("FAIL before-admission-commit", record["result"]["output"])
                    repeat = read_json(root / "diagnostics/claude2-repeat.json")
                    for key in ("patchSha256", "dispatchSha256", "changes"):
                        self.assertEqual(record[key], repeat[key])
                    record = repeat
                    self.assertEqual(record["result"]["output"].count(": marker created"), 8)
                result = record["result"]
                self.assertEqual(tests["command"], result["command"])
                self.assertEqual(result["kind"], "failed")
                self.assertEqual(result["exitCode"], 1)
                self.assertIn("marker", result["output"])
                self.assertIn("before-admission-commit", result["output"])

    def test_revised_packet(self):
        """Expose a one-shot fault to hook authors and reserve service ports only for Node suites."""
        for arm in (*ARMS, *DOTNET_ARMS):
            with self.subTest(arm=arm):
                revised = packet(arm)
                self.assertIn("fail only the first reserve", revised)
                self.assertIn("same process while the hook environment is still set", revised)
                self.assertIn("Retain that failure for retries", revised)
                self.assertEqual("PORT=0" in revised, arm in ARMS)
                self.assertEqual("PGPORT (5432)" in revised, arm in ARMS)
                self.assertEqual("Temporal occupies 7233" in revised, arm == "conventional-typescript")
        self.assertNotIn("EVAL_FAIL", observer_packet())
        self.assertIn("Do not implement hooks", observer_packet())

    def test_revised_fixture(self):
        """Allow only the exact new task in place of the original, preserving the controller suffix."""
        for arm in ARMS:
            dispatch = read_json(DURABLE / "matched-01" / arm / "dispatch.json")
            old = POLICY.prompt(packet(arm, legacy=True))
            dispatch["packet"] = POLICY.prompt(packet(arm)) + dispatch["packet"][len(old):]
            verify_matched_fixture(arm, dispatch, claude=False)
            dispatch["packet"] = dispatch["packet"].replace("PORT=0", "PORT=5432")
            with self.assertRaises(ValueError):
                verify_matched_fixture(arm, dispatch, claude=False)

    def test_dynamic_port_replays(self):
        """Recreate the diagnostic variants and bind their passing logs to the original failing suites."""
        for arm, turn in (("effect", 2), ("effect", 3), ("conventional-typescript", 2)):
            with self.subTest(arm=arm, turn=turn), tempfile.TemporaryDirectory() as tmp:
                folder = matched_report.folder_for(arm, "claude", turn)
                work = Path(tmp) / "work"
                self.check_starting_files(folder, read_json(folder / "dispatch.json"), arm, work)
                self.assertEqual(read_json(folder / "tests.json")["kind"], "failed")
                base = matched_report.OUTPUT / "ports" / f"{arm}-claude{turn}"
                diagnostic = read_json(base.with_suffix(".json"))
                self.assertEqual(diagnostic["patchSha256"], sha(folder / "submission.patch"))
                subprocess.run(["git", "apply", "--unidiff-zero", str(base.with_suffix(".patch"))],
                               cwd=work, check=True)
                self.assertEqual(diagnostic["serverSha256"], sha(work / "src/server.ts"))
                self.assertEqual(diagnostic["testSha256"], sha(work / "tests/recovery.test.js"))
                self.assertEqual((diagnostic["kind"], diagnostic["exitCode"]), ("passed", 0))

    def test_terminal_followup(self):
        """Check the same-process follow-up and post-restart retention against frozen outcomes."""
        for arm, provider, turn, passed in (
            ("conventional", "gpt", 2, False), ("conventional", "gpt", 3, False),
            ("effect", "claude", 1, False), ("effect", "claude", 2, True),
            ("conventional", "claude", 2, True),
        ):
            with self.subTest(arm=arm, provider=provider, turn=turn):
                folder = matched_report.folder_for(arm, provider, turn)
                cases = read_json(folder / "grade.json")["cases"]
                case, = (item for item in cases if item["point"] == "terminal-failure")
                self.assertEqual(case["completion"], [500, {"code": "ExecutionFailed"}])
                if passed:
                    self.assertEqual(case["kind"], "passed")
                    self.assertEqual(case["physical"]["rows"], [["b", "stock", 5]])
                else:
                    self.assertEqual(case["kind"], "behavior")
                    self.assertIn("follow-up b", case["detail"])

    def test_dispatch(self):
        """All arms must use the same budget, model and controller with no shared solution."""
        settings = set()
        for arm in [*ARMS, *DURABLE_TASK_ARMS]:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                folder = DURABLE / "matched-01" / arm
                dispatch = read_json(folder / "dispatch.json")
                self.assertEqual(dispatch["arm"], arm)
                self.assertTrue(dispatch["packet"].startswith(POLICY.prompt(packet(arm, legacy=True))))
                self.assertEqual(dispatch["tokens"], POLICY.limit)
                self.assertEqual(dispatch["tokenPolicy"], POLICY.name)
                settings.add((dispatch["model"], dispatch["controller"], dispatch["seconds"]))
                self.check_starting_files(folder, dispatch, arm, Path(tmp) / "work")
        self.assertEqual(len(settings), 1)

    def check_starting_files(self, folder, dispatch, arm, work):
        """Reconstruct each provider's public files before applying its own submission."""
        self.copy_starting_files(arm, work)
        self.assertEqual(files(work), {name: digest for name, digest in dispatch["source"].items()
                                       if not name.startswith("packages/")})
        self.check_submission(folder, work)

    def copy_starting_files(self, arm, work):
        """Reconstruct public matched inputs without a local package cache."""
        if arm in DOTNET_ARMS:
            with patch("matched_durability.stage_packages"):
                dotnet_inputs(arm, work)
        else:
            shutil.copytree(ROOT / "conditions" / arm, work,
                            ignore=shutil.ignore_patterns("node_modules", "dist"))
            for name in ("package.json", "package-lock.json"):
                shutil.copyfile(PILOT / "native" / arm / name, work / name)

    def test_claude_dispatches(self):
        """Compare four new sessions with their historical GPT fixtures and replay their counters."""
        for arm in ["conventional", *ARMS]:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                folder = DURABLE / "claude-02" / arm
                dispatch = read_json(folder / "dispatch.json")
                self.assertEqual(dispatch["controller"], claude_author.VERSION)
                self.assertEqual(dispatch["model"], claude_author.MODEL)
                self.assertEqual(read_json(folder / "session.json")["tools"], {"participant": ["shell"]})
                if arm in ARMS:
                    verify_matched_fixture(arm, dispatch, claude=True)
                else:
                    expected = read_json(DURABLE / "matched-01" / arm / "dispatch.json")
                    # Each cold .NET build exports its own blank PostgreSQL dump.
                    expected.update(controller=claude_author.VERSION, model=claude_author.MODEL,
                                    databaseSha256=dispatch["databaseSha256"])
                    expected["packet"] = expected["packet"].replace(
                        "You may use executable .NET test\nprojects.", recovery_instructions())
                    self.assertEqual(dispatch, expected)
                self.check_starting_files(folder, dispatch, arm, Path(tmp) / "work")

    def test_claude_recovery_results(self):
        """Preserve the dispatch timing distinction, setup retries and the named Effect failure."""
        for arm in ["conventional", *ARMS]:
            with self.subTest(arm=arm):
                folder = DURABLE / "claude-02" / arm
                grade = read_json(folder / "grade.json")
                cases = {c["point"]: c for c in grade["cases"]}
                failures = [point for point, case in cases.items() if case["kind"] != "passed"]
                self.assertEqual(failures, ["terminal-failure"] if arm == "effect" else [])
                self.assertFalse(cases["before-dispatch"]["acknowledgedBeforeRestart"])
                self.assertTrue(cases["after-reserve"]["acknowledgedBeforeRestart"])
                self.assertEqual(read_json(folder / "tests.json")["kind"], "passed")
                if arm != "alchemy":
                    prior = read_json(folder / "prior-attempts.json")
                    self.assertEqual(prior["patchSha256"], sha(folder / "submission.patch"))
                    self.assertEqual(len(prior["attempts"]), 2 if arm == "conventional-typescript" else 1)
                    for attempt in prior["attempts"]:
                        self.assertEqual(attempt["grade"]["kind"], "setup")
                if arm in ("effect", "alchemy"):
                    observed = [c["scheduler"]["messages"] for c in cases.values() if "scheduler" in c]
                    self.assertEqual(len(observed), 9)
                    for messages in observed:
                        tags = {m["tag"] for m in messages}
                        self.assertEqual(tags, {"run", "activity"} if arm == "alchemy" else {"run"})

    def test_changed_claude_fixture(self):
        """Reject a changed dependency image even if the source and task are identical."""
        dispatch = read_json(DURABLE / "matched-01/effect/dispatch.json")
        del dispatch["execServerSha256"]
        dispatch["authorImage"] = "wrong"
        with self.assertRaises(ValueError):
            verify_matched_fixture("effect", dispatch, claude=True)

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

    def test_standard_native_grade(self):
        """Exercise the standard evaluator on the archived negative control without starting services."""
        prior = DURABLE / "claude-02/effect"
        dispatch = read_json(prior / "dispatch.json")
        report = read_json(native_history.REPORT / "claude/effect.json")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "session"
            session.mkdir()
            for name in ("session.json", "dispatch.json", "checkpoint.json", "database.dump"):
                shutil.copyfile(prior / name, session / name)
            (session / "events.jsonl").write_bytes(gzip.decompress((prior / "events.jsonl.gz").read_bytes()))
            seed = root / "stage/evidence/effect"
            seed.mkdir(parents=True)
            record(seed / "checkpoint.json", dispatch)
            source = root / "trees/effect/work"
            self.copy_starting_files("effect", source)
            work = session / "work"
            shutil.copytree(source, work)
            subprocess.run(["git", "apply", str(prior / "submission.patch")], cwd=work, check=True)
            destination = root / "output"
            with (patch.object(recovery, "grade", return_value=dict(kind="passed")),
                  patch.object(native_history, "probe", return_value={k: report[k] for k in ("kind", "cases")}) as probe,
                  patch("builtins.print")):
                evaluate("effect", root, destination, None, Path("claude"))
            probe.assert_called_once()
            self.assertEqual(probe.call_args.args[1:], (dispatch, seed / "database.dump", dispatch["databaseSha256"]))
            self.assertEqual(read_json(destination / "native.json"), dict(report, compliance="failed"))
            for name in ("grade.json", "tests.json"):
                self.assertEqual(read_json(destination / name), dict(kind="passed"))

    def test_effect_repeats(self):
        """Validate independent repeat archives, controller consistency and the pinned fixture."""
        for provider in ("gpt", "claude"):
            dispatches = []
            for turn in (2, 3):
                with self.subTest(provider=provider, turn=turn), tempfile.TemporaryDirectory() as tmp:
                    folder = DURABLE / "effect-repeat-01" / f"{provider}{turn}"
                    dispatch = read_json(folder / "dispatch.json")
                    verify_matched_fixture("effect", dispatch, claude=provider == "claude")
                    if provider == "claude":
                        self.assertEqual(dispatch, read_json(DURABLE / "claude-02/effect/dispatch.json"))
                    dispatches.append(dispatch)
                    self.check_starting_files(folder, dispatch, "effect", Path(tmp) / "work")
                    self.check_native_report(folder, read_json(folder / "native.json"))
            self.assertEqual(dispatches[0], dispatches[1])

    def check_native_report(self, folder, report):
        """Bind a native report to its frozen inputs and reclassify all observed histories."""
        self.assertEqual(report["dispatchSha256"], sha(folder / "dispatch.json"))
        self.assertEqual(report["patchSha256"], sha(folder / "submission.patch"))
        self.assertEqual(report["compliance"], native_history.compliance(report))
        for case in report.get("cases", {}).values():
            if "runs" in case:
                self.assertEqual(case["baseline"], [])
                self.assertEqual(native_history.classify(case["runs"]), case["kind"])

    def test_port_diagnostics(self):
        """Confirm the supplementary reruns used the original submissions and recorded bind failures."""
        folder = DURABLE / "effect-repeat-01"
        for turn in ("claude2", "claude3"):
            with self.subTest(turn=turn):
                diagnostic = read_json(folder / f"{turn}-ports.json")
                self.assertEqual(diagnostic["patchSha256"], sha(folder / turn / "submission.patch"))
                self.assertIn(dict(code="EADDRINUSE", port=int(diagnostic["postgresPort"])), diagnostic["events"])
                self.assertEqual(diagnostic["tests"]["kind"], "failed")

    def test_integrated_controls(self):
        """Preserve both the positive and negative control independently of the submitted suites."""
        for arm, expected in (("cohesive", "passed"), ("effect", "failed")):
            result = read_json(DURABLE / "effect-repeat-01/controls" / f"{arm}.json")
            self.check_native_report(native_history.archive("claude", arm), result["native"])
            self.assertEqual(result["native"]["compliance"], expected)
            self.assertEqual(result["grade"]["kind"], "passed" if arm == "cohesive" else "behavior")
            self.assertEqual(result["tests"]["kind"], "passed")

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
        prompt = POLICY.prompt(packet("cohesive", legacy=True))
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
            expected = prepare_observer(Path(tmp), historical=True)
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
            original = prepare_observer(root / "original", historical=True)
            updated = prepare_observer(root / "updated", core_replay=True, historical=True)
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
        """Check fixed-core dispatches with the declared changes in instructions and author."""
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
        revised = expected["packet"].replace("You may use executable .NET test\nprojects.", recovery_instructions())
        contract = dict(expected, packet=revised)
        claude = DURABLE / "claude-01/run"
        for run in (folder / "a", folder / "b", DURABLE / "test-contract-01/run", claude):
            with self.subTest(run=run), tempfile.TemporaryDirectory() as tmp:
                dispatch = read_json(run / "dispatch.json")
                legacy = run.parent == folder
                self.assertEqual(legacy_test_packet(dispatch["packet"]), legacy)
                if run == claude:
                    self.assertEqual(dispatch, dict(contract, model=claude_author.MODEL, controller=claude_author.VERSION))
                    self.assertEqual(read_json(run / "session.json")["tools"], {"participant": ["shell"]})
                else:
                    self.assertEqual(dispatch, expected if legacy else contract)
                self.check_fixed_core_submission(run, Path(tmp) / "work", source)
                grade = read_json(run / "grade.json")
                if grade["kind"] in ("passed", "behavior"):
                    self.assertEqual(grade["observer"], observer)
                    self.assertRegex(grade["applicationSha256"], "^[a-f0-9]{64}$")

    def check_fixed_core_submission(self, run, work, source):
        """Apply the observer entry point and core fix before replaying an archived Cohesive turn."""
        prior = DURABLE / "observer-01"
        delta = read_json(DURABLE / "observer-02/source.json")
        with patch("matched_durability.stage_packages"):
            dotnet_inputs("cohesive", work, retention=True)
        subprocess.run(["git", "apply", str(prior / "entry.patch")], cwd=work, check=True)
        apply_fixed_core(work)
        trusted = run.parent.parent in (TRUSTED, EFFICIENCY)
        experimental = run.parent.parent == FACTORIAL or trusted
        if run.parent == POLICIES or experimental:
            apply_policies(work)
            delta.update(read_json(POLICIES / "source.json"))
        if experimental:
            install_storage(work)
            delta.update(read_json(CONCURRENCY / "source.json"))
            if trusted:
                trusted_inputs(work)
                delta.update(read_json(TRUSTED / "source.json"))
                if "compact" in EFFICIENCY_ARMS[run.parent.name]:
                    compact_inputs(work)
                    delta.update(files(EFFICIENCY / "inputs/compact"))
            for factor in CONFIGURATIONS.get(run.parent.name, ()):
                shutil.copytree(FACTORIAL / "inputs" / factor, work, dirs_exist_ok=True)
        if not trusted and f"{EXAMPLE.name}/Program.cs" in source:
            (work / EXAMPLE.name).mkdir()
            for name in ("Program.cs", "Echo.csproj"):
                base = POLICIES if experimental else run.parent
                shutil.copyfile(base / EXAMPLE.name / name, work / EXAMPLE.name / name)
        self.assertEqual(files(work), {k: v for k, v in source.items()
                                       if not k.startswith(("packages/", "docs/")) or k in delta})
        self.check_submission(run, work)

    def test_factor_inputs(self):
        """Ensure each independent addition is disjoint, reversible by selection and fails closed."""
        manifests = {}
        for configuration in CONFIGURATIONS:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                work = root / "trees/cohesive/work"
                work.mkdir(parents=True)
                checkpoint = root / "stage/evidence/cohesive/checkpoint.json"
                checkpoint.parent.mkdir(parents=True)
                record(checkpoint, dict(source={}, databaseSha256="seed"))
                supplement(root, configuration)
                manifests[configuration] = files(work)
                self.assertEqual(configuration_for(files(work)), configuration)
                self.assertEqual(read_json(checkpoint), dict(source=files(work), databaseSha256="seed"))
                if configuration != "control":
                    with self.assertRaises(ValueError):
                        supplement(root, configuration)
        self.assertFalse(manifests["control"])
        self.assertEqual(list(manifests["discovery"]), ["SDK-INDEX.md"])
        self.assertEqual(len(manifests["scaffold"]), 4)
        self.assertEqual(manifests["both"], manifests["discovery"] | manifests["scaffold"])
        starter = FACTORIAL / "inputs/scaffold" / Path(TEST_PROJECT).parent
        self.assertIn("return 1;", (starter / "Program.cs").read_text())

    def test_trusted_example(self):
        """Check the new SDK pin, recovery example and observer selection against the Docker smoke."""
        smoke = read_json(TRUSTED / "smoke.json")
        self.assertEqual(smoke["exitCode"], 0)
        self.assertEqual(smoke["failureExit"], 7)
        self.assertIn("host killed", smoke["output"])
        self.assertIn("reader recovered", smoke["output"])
        original = read_json(FACTORIAL / "discovery/gpt1/dispatch.json")["source"]
        expected = matched_report.updated_source(original, TRUSTED, TRUSTED, "Cohesive.Adapters.AspNet")
        self.assertEqual(smoke["source"], expected)
        self.assertEqual(configuration_for(expected), "trusted")
        self.assertEqual(observer_lock(expected), TRUSTED / "observer.patch")
        package, = read_json(TRUSTED / "dependency-manifest.json")["packages"]
        with self.assertRaises(ValueError):
            observer_lock({**expected, "packages/" + package["file"]: "different"})
        self.assertNotEqual(observer_lock(original), observer_lock(expected))
        for name in ("SDK-INDEX.md", "brief.sh", "DURABLE-EXAMPLE/Recovery.cs",
                     "DURABLE-EXAMPLE/Program.cs", "DURABLE-EXAMPLE/Echo.csproj"):
            self.assertEqual(expected[name], sha(TRUSTED / name))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare_observer(root, core_replay=True, policies=True)
            subprocess.run(["git", "apply", str(observer_lock(expected))], cwd=root, check=True)
            lock = read_json(root / "tests/Fulfillment.TestHost/packages.lock.json")
            package = lock["dependencies"]["net10.0"]["Cohesive.Adapters.AspNet"]
            self.assertEqual(package["resolved"], "0.1.0-eval.f6f7e271")

    def test_trusted_identity_replays(self):
        """Apply the two principal-preservation controls and verify both original denials were missed."""
        for name in ("claude2", "claude3"):
            folder = TRUSTED / "diagnostics"
            replay = read_json(folder / f"{name}.json")
            original = FACTORIAL / replay["session"]
            change = folder / f"{name}.patch"
            self.assertEqual(replay["dispatchSha256"], sha(original / "dispatch.json"))
            self.assertEqual(replay["patchSha256"], sha(original / "submission.patch"))
            self.assertEqual(replay["changeSha256"], sha(change))
            self.assertEqual(read_json(original / "callers.json")["failure"], "reader-cannot-admit")
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "work"
                self.check_fixed_core_submission(original, work, read_json(original / "dispatch.json")["source"])
                subprocess.run(["git", "apply", str(change)], cwd=work, check=True)
                self.assertEqual(sha(work / "src/Fulfillment.Application/FulfillmentBackend.cs"),
                                 replay["modifiedSha256"])
            self.assertEqual(replay["kind"], "passed")
            self.assertEqual(len(replay["checks"]), 22)
            self.assertTrue(all(c["passed"] for c in replay["checks"]))

    def test_trusted_comparison(self):
        """Replay the six new submissions and preserve the six discovery controls."""
        rows = matched_report.trusted_trials()
        self.assertEqual(rows, read_json(TRUSTED / "sessions.json"))
        self.assertEqual(matched_report.factorial_table(rows, trusted=True), (TRUSTED / "results.md").read_text())
        self.assertEqual(len(rows), 12)
        self.check_guide_archives(TRUSTED, rows[6:])
        for row in rows[6:]:
            folder = TRUSTED / row["session"]
            callers = read_json(folder / "callers.json")
            if row["callers"] == "passed":
                self.assertEqual(len(callers["checks"]), 22)
                self.assertTrue(all(case["passed"] for case in callers["checks"]))
        limit = read_json(TRUSTED / "interrupted.json")
        self.assertFalse(limit["graded"])
        self.assertEqual(limit["dispatchSha256"], sha(TRUSTED / "trusted/claude1/dispatch.json"))

    def test_compact_input_boundary(self):
        """Refuse extra files before staging the compact guide, even if a result was misplaced."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(EFFICIENCY / "inputs", root / "inputs")
            (root / "inputs/compact/submission.patch").touch()
            with patch("matched_durability.EFFICIENCY", root):
                with self.assertRaisesRegex(ValueError, "Unexpected compact"):
                    compact_inputs(root / "work")
            self.assertFalse((root / "work").exists())

    def test_efficiency_diagnostics(self):
        """Bind unscored replays to their frozen applications and isolate the observer change."""
        diagnostics = EFFICIENCY / "diagnostics"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare_observer(root, core_replay=True, policies=True)
            subprocess.run(["git", "apply", str(TRUSTED / "observer.patch")], cwd=root, check=True)
            original = files(root)
            subprocess.run(["git", "apply", str(diagnostics / "registration.patch")], cwd=root, check=True)
            changed = files(root)
        self.assertEqual([k for k in original if original[k] != changed[k]], ["tests/Fulfillment.TestHost/Program.cs"])
        for path in diagnostics.glob("*.json"):
            run = read_json(path)
            folder = EFFICIENCY / run["session"]
            with self.subTest(session=run["session"]):
                self.assertEqual(sha(folder / "submission.patch"), run["patchSha256"])
                self.assertEqual(sha(folder / "dispatch.json"), run["dispatchSha256"])
                first = read_json(folder / "grade.json")
                digest = read_json(folder / "callers.json")["applicationSha256"]
                self.assertEqual(len(run["replays"]), 1 if first["kind"] == "startup" else 2)
                for result in run["replays"]:
                    self.assertEqual(result["applicationSha256"], digest)
                    if first["kind"] == "startup":
                        self.assertIn("observer requires a process host factory", first["detail"])
                        self.assertEqual(result["observer"], changed)
                        self.assertEqual(matched_report.recovery_score(result)["kind"], result["kind"])
                    else:
                        self.assertEqual(result["observer"], original)
                        self.assertEqual([c["point"] for c in result["cases"]], [run["point"]])
                        self.assertIn(run["point"], matched_report.recovery_score(first)["failures"])

    def test_efficiency_inputs(self):
        """Verify the two changes are independent and preserve all other author inputs."""
        manifests = {}
        for arm in EFFICIENCY_ARMS:
            folder = EFFICIENCY / arm / "gpt1"
            dispatch = read_json(folder / "dispatch.json")
            manifests[arm] = dispatch
            self.assertEqual(observer_lock(dispatch["source"]), TRUSTED / "observer.patch")
        original = read_json(TRUSTED / "trusted/gpt1/dispatch.json")
        self.assertEqual(manifests["trusted"], original)
        for plain, limited in (("trusted", "bounded"), ("compact", "combined")):
            self.assertEqual(manifests[limited], dict(manifests[plain], shellOutput=output_policy()))
        retained = {k: v for k, v in original["source"].items() if not k.startswith("docs/")}
        self.assertEqual(manifests["compact"], dict(original, source=retained | files(EFFICIENCY / "inputs/compact")))
        self.assertEqual([k for k in manifests["compact"]["source"] if k.startswith("docs/")],
                         ["docs/AcceptedProcesses.md"])

    def test_efficiency_reports(self):
        """Reconstruct all 24 submissions, checking output summaries and the original baseline."""
        rows = matched_report.efficiency_trials()
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows, read_json(EFFICIENCY / "sessions.json"))
        self.assertEqual(matched_report.factorial_table(rows, efficiency=True), (EFFICIENCY / "results.md").read_text())
        self.assertEqual(efficiency_traces.volume_table(rows), (EFFICIENCY / "volume.md").read_text())
        self.check_guide_archives(EFFICIENCY, rows)
        for attempt in read_json(EFFICIENCY / "excluded.json"):
            self.assertFalse(attempt["graded"])
            self.assertNotEqual(attempt["dispatchSha256"], sha(EFFICIENCY / attempt["session"] / "dispatch.json"))
        for row in rows:
            if "bounded" in EFFICIENCY_ARMS[row["configuration"]]:
                summary = efficiency_traces.archived(EFFICIENCY / row["session"])
                # Controller text formatting and UTF-8 replacement can add a few bytes.
                self.assertLessEqual(summary["largest"], 6100)
        baseline = efficiency_traces.baseline()
        self.assertEqual(read_json(EFFICIENCY / "baseline.json"), baseline)
        signals = read_json(EFFICIENCY / "gpt-signals.json")
        self.assertEqual(len(signals), 6)
        for row in baseline:
            if "/gpt" in row["session"]:
                stats = signals[row["session"]]
                self.assertEqual(stats["traceSha256"], row["traceSha256"])
                self.assertEqual(sum(stats["outputBytes"].values()), row["visible"])
                self.assertTrue(set(stats["mentions"]) <= set(efficiency_traces.TERMS))

    def test_factorial_trials(self):
        """Check every new submission and ensure the verified table retains separate suite outcomes."""
        rows = matched_report.factorial_trials()
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows, read_json(FACTORIAL / "sessions.json"))
        self.assertEqual(matched_report.factorial_table(rows), (FACTORIAL / "results.md").read_text())
        self.check_guide_archives(FACTORIAL, rows)
        for row in rows:
            folder = FACTORIAL / row["session"]
            self.assertEqual(configuration_for(read_json(folder / "dispatch.json")["source"]),
                             row["configuration"])
            self.assertEqual(row["complete"], row["independent"] and row["suite"] == "passed")

    def test_example_comparison(self):
        """Reconcile the guide experiment, including the exact delta and redacted shell evidence."""
        smoke = read_json(EXAMPLE.parent / "smoke.json")
        self.assertEqual(smoke["exitCode"], 0)
        for name in ("Echo.csproj", "Program.cs"):
            self.assertEqual(smoke["source"][name], sha(EXAMPLE / name))
        startup = read_json(EXAMPLE.parent / "guides-claude-startup.json")
        self.assertEqual(startup["patchSha256"], sha(EXAMPLE.parent / "guides-claude/submission.patch"))
        rows = matched_report.example_comparison()
        self.assertEqual(rows, read_json(EXAMPLE.parent / "sessions.json"))
        self.check_guide_archives(EXAMPLE.parent, rows)

    def test_named_policy_inputs(self):
        """Verify pinned echo behavior and the hidden host's adapter lock independently of candidates."""
        smoke = read_json(POLICIES / "smoke.json")
        self.assertEqual(smoke["exitCode"], 0)
        self.assertEqual(smoke["http"][:3], ["403", "202", "403"])
        self.assertEqual(smoke["http"][-1], "200")
        self.assertTrue(all(status == "202" for status in smoke["http"][3:-1]))
        for name in ("Echo.csproj", "Program.cs"):
            self.assertEqual(smoke["source"][name], sha(POLICIES / EXAMPLE.name / name))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare_observer(root, core_replay=True, policies=True)
            lock = read_json(root / "tests/Fulfillment.TestHost/packages.lock.json")
            adapter = lock["dependencies"]["net10.0"]["Cohesive.Adapters.AspNet"]
            self.assertEqual(adapter["resolved"], "0.1.0-eval.b62428bd")

    def test_capacity_recheck(self):
        """Bind the separate diagnostic to a one-count edit in the original test, preserving its failure."""
        folder = POLICIES / "guides-claude3"
        report = read_json(POLICIES / "capacity-recheck.json")
        self.assertEqual(report["patchSha256"], sha(folder / "submission.patch"))
        self.assertEqual(read_json(folder / "tests.json")["kind"], "failed")
        self.assertEqual(report["kind"], "passed")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            self.check_fixed_core_submission(folder, work, read_json(folder / "dispatch.json")["source"])
            source = work / Path(TEST_PROJECT).parent / "Program.cs"
            self.assertEqual(source.read_text().count("var existing = 8;"), 1)
            source.write_text(source.read_text().replace("var existing = 8;", "var existing = 7;"))
            self.assertEqual(sha(source), report["modifiedTestSha256"])

    def test_named_policy_comparison(self):
        """Check all twelve paired author turns and their three-turn summaries."""
        rows = matched_report.example_comparison(policies=True)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows, read_json(POLICIES / "sessions.json"))
        self.assertEqual(matched_report.policy_table(rows), (POLICIES / "results.md").read_text())
        self.check_guide_archives(POLICIES, rows)

    def check_guide_archives(self, root, rows):
        """Rebuild each guide condition, reapply its submission and check redaction and native evidence."""
        for row in rows:
            folder = root / row["session"]
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                source = read_json(folder / "dispatch.json")["source"]
                self.check_fixed_core_submission(folder, Path(tmp) / "work", source)
                self.check_native_report(folder, read_json(folder / "native.json"))
                for event in matched_report.trace_events(folder / "events.jsonl.gz"):
                    if event["method"] == "item/completed":
                        allowed = {"type", "status", "durationMs", "exitCode", "category", "outputBytes"}
                        self.assertLessEqual(event["params"]["item"].keys(), allowed)

    def test_remaining_repeats(self):
        """Reconstruct the other sixteen fresh submissions and prove they match the comparison fixtures."""
        for arm in ("conventional", "cohesive", "conventional-typescript", "alchemy"):
            for provider in matched_report.PROVIDERS:
                for turn in (2, 3):
                    folder = matched_report.folder_for(arm, provider, turn)
                    with self.subTest(folder=folder), tempfile.TemporaryDirectory() as tmp:
                        dispatch = read_json(folder / "dispatch.json")
                        matched_report.verify_repeat(dispatch, arm, provider)
                        work = Path(tmp) / "work"
                        if arm == "cohesive":
                            self.check_fixed_core_submission(folder, work, dispatch["source"])
                        else:
                            self.check_starting_files(folder, dispatch, arm, work)
                        self.check_native_report(folder, read_json(folder / "native.json"))

    def test_comparison_report(self):
        """Reconcile every published count and link with the selected sessions and historical regrades."""
        rows = matched_report.matrix()
        self.assertEqual(len(rows), 30)
        for row in rows:
            budget = row["budget"]
            self.assertEqual(row["charged"], budget["openingInput"] + budget["laterInput"] + budget["output"])
            self.assertLessEqual(budget["nonzero"], budget["commands"])
        self.assertEqual(rows, read_json(matched_report.OUTPUT / "sessions.json"))
        self.assertEqual(matched_report.table(rows), (matched_report.OUTPUT / "results.md").read_text())

    def test_partial_grading(self):
        """An interrupted schedule cannot be scored as a behavioral failure or a complete pass."""
        grade = dict(kind="startup", point="after-reserve", cases=[dict(point="none", kind="passed")])
        self.assertEqual(matched_report.recovery_score(grade), dict(kind="startup", point="after-reserve", observed=1))
        with self.assertRaises(ValueError):
            matched_report.recovery_score(dict(grade, kind="passed"))

    def test_paired_observer_replay(self):
        """Tie both regrades to unchanged submissions and the same corrected observer."""
        folder = DURABLE / "claude-01"
        first = read_json(folder / "run/grade.json")
        self.assertEqual((first["kind"], first["point"]), ("startup", "before-admission-commit"))
        self.assertIn("Sequence contains more than one matching element", first["detail"])
        with tempfile.TemporaryDirectory() as tmp:
            observer = prepare_observer(Path(tmp), core_replay=True)
        original = read_json(DURABLE / "test-contract-01/run/grade.json")
        self.assertEqual([k for k in observer if original["observer"][k] != observer[k]],
                         ["tests/Fulfillment.TestHost/Program.cs"])
        for name, run in (("claude", folder / "run"), ("gpt", DURABLE / "test-contract-01/run")):
            with self.subTest(name=name):
                replay = read_json(folder / f"{name}.json")
                self.assertEqual(replay["patchSha256"], sha(run / "submission.patch"))
                self.assertEqual(replay["tests"], read_json(run / "tests.json"))
                self.assertEqual(replay["tests"]["kind"], "passed")
                grade = replay["grade"]
                self.assertEqual(grade["observer"], observer)
                self.assertEqual([c["point"] for c in grade["cases"]], [*recovery.protocol.POINTS, "capacity"])
                self.assertTrue(all(c["kind"] == "passed" for c in grade["cases"]))
                for case in grade["cases"]:
                    if case["point"] not in ("none", "capacity"):
                        self.assertIn("barrier", case)

    def test_contract_trial(self):
        """Verify the archived suite ran under the stated command alongside the independent cases."""
        run = DURABLE / "test-contract-01/run"
        suite = read_json(run / "tests.json")
        self.assertEqual(suite["command"], [*TEST_RUN, "/tmp/work/" + DOTNET.program[1]])
        self.assertEqual((suite["kind"], suite["exitCode"]), ("passed", 0))
        grade = read_json(run / "grade.json")
        self.assertEqual(grade["kind"], "passed")
        self.assertEqual(grade["cases"][-1]["initialStatuses"], [202] * 5)

    def test_contract_replays(self):
        """Verify provenance and command selection for the five historical suite checks."""
        folder = DURABLE / "test-contract-01"
        cases = {
            "matched-01/conventional": "passed",
            "matched-01/cohesive": "passed",
            "discovery-01/run": "build",
            "retention-01/run": "passed",
            "observer-02/b": "failed",
        }
        for source, kind in cases.items():
            with self.subTest(source=source):
                saved = read_json(folder / (source.replace("/", "-") + ".json"))
                self.assertEqual(saved["source"], source)
                self.assertEqual(saved["patchSha256"], sha(DURABLE / source / "submission.patch"))
                result = saved["result"]
                self.assertEqual(result["kind"], kind)
                if kind == "build":
                    self.assertEqual(result["command"], list(TEST_BUILD))
                    self.assertIn("NU1101", result["output"])
                else:
                    self.assertEqual(result["command"], [*TEST_RUN, "/tmp/work/" + DOTNET.program[1]])
                    self.assertEqual(result["exitCode"] == 0, kind == "passed")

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

    def test_dispatch_before_or_after_acknowledgment(self):
        """An inline dispatch can block the POST. A delivered receipt must still suppress resubmission."""
        saved = dict(operationId="x", resultUrl="/fulfillment/results/x")
        for acknowledged in (False, True):
            with self.subTest(acknowledged=acknowledged):
                killed = Event()
                started = Event()
                evidence = dict(point="before-dispatch", receipt=saved, completion=[200, {}], physical={})

                def post(request):
                    """Block the first inline request until the evaluator interrupts the host."""
                    first = not started.is_set()
                    started.set()
                    if first and not acknowledged:
                        self.assertTrue(killed.wait(2))
                        raise recovery.protocol.ConnectionDropped("worker killed")
                    return 202, saved

                with (patch.object(recovery, "serve"), patch.object(recovery, "Client") as client,
                      patch.object(recovery, "barrier") as barrier,
                      patch.object(recovery, "kill", side_effect=lambda host: killed.set()),
                      patch.object(recovery, "verify_completion") as finish,
                      patch.object(recovery, "ledger", return_value={}),
                      patch.object(recovery, "get", return_value=evidence["completion"])):
                    client.return_value.post.side_effect = post
                    barrier.side_effect = lambda *args, **kwargs: self.assertTrue(started.wait(2))
                    recovery.scenario("host", "db", evidence)
                barrier.assert_called_once()
                self.assertEqual(finish.call_args.args[-2], saved if acknowledged else None)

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
        from cohesive_evals.harness.budget import token_update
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
