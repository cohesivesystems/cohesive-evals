"""Guard the shared authoring driver against lost fixture options and discarded evidence."""
import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

import author_session as driver
from cohesive_evals.runtimes import node
from freeze_session import freeze
from grade_release import serve


class SessionServicesTests(unittest.TestCase):
    """Exercise service selection independently of the candidate and the Docker runtime."""

    def setUp(self):
        """Create an empty authoring directory and a mock database lifecycle."""
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.database = self.enterContext(patch.object(driver, "carried_database"))

    def services(self, checkpoint, **options):
        """Open the fixture combination requested by a synthetic checkpoint."""
        return driver.session_services("host", self.root / "database.dump", "digest",
                                       self.root, checkpoint, **options)

    def test_pinned_server_checks_sidecar_assets_and_mount_mode(self):
        """A matching tool list alone cannot establish which example the author will see."""
        dll = self.root / "server.dll"
        dll.write_bytes(b"expected")
        tree = json.dumps(driver.files(self.root), sort_keys=True).encode()
        pins = dict(serverTreeSha256=hashlib.sha256(tree).hexdigest(), containerOptions=["docker", "/tool:ro"])
        server = dict(command="docker", args=[f"{self.root}:/tool:ro"])
        launch = dict(mcpServers=dict(cohesive=server))
        driver.check_server(launch, pins)
        dll.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "server files"):
            driver.check_server(launch, pins)
        server["args"] = [f"{self.root}:/tool:rw"]
        with self.assertRaisesRegex(ValueError, "launch options"):
            driver.check_server(launch, pins)

    def test_ranked_controller_matches_frozen_dispatches(self):
        """A host CLI upgrade must fail before cold preparation, even with a pinned execution server."""
        from growth import check_ranked_controller, prepare_ranked_sdk, ranked_sdk_trial

        trial, _ = ranked_sdk_trial()
        with patch("growth.subprocess.check_output", return_value="codex-cli 0.169.0\n"):
            check_ranked_controller(trial)
        with patch("growth.subprocess.check_output", return_value="codex-cli 0.177.1\n"):
            with self.assertRaisesRegex(ValueError, "requires codex-cli 0.169.0.*found codex-cli 0.177.1"):
                prepare_ranked_sdk(self.root, self.root, self.root, self.root, self.root)

    def test_check_timing_dispatch(self):
        """The pinned overlay changes the effective check without changing the source manifest."""
        arm = "conventional"
        work = self.root / arm / "work"
        work.mkdir(parents=True)
        check = work / "check"
        check.write_text("#!/bin/sh\nset -eu\ntrue\n")
        check.chmod(0o755)
        seed = self.root / "evidence" / arm
        seed.mkdir(parents=True)
        (self.root / "task.md").write_text("original")
        overlay = self.root / "pins"
        driver.check_timing.overlay(check, overlay)
        checkpoint = dict(source=driver.files(work), databaseSha256="test", checkTiming=driver.files(overlay))

        def attempt(folder):
            """Launch with a disposable output tree and intercept the controller."""
            driver.record(seed / "checkpoint.json", checkpoint)
            asyncio.run(driver.author(arm, self.root, self.root / "exec", self.root / folder,
                                      None, None, stage=self.root))

        with patch.object(driver.subprocess, "check_output", return_value="stable"), patch.object(
                driver, "controller", side_effect=RuntimeError("intercepted")) as controller:
            with self.assertRaisesRegex(RuntimeError, "intercepted"):
                attempt("timed")
            dispatch = json.loads((self.root / "timed/dispatch.json").read_bytes())
            self.assertEqual(dispatch["checkTiming"], checkpoint["checkTiming"])
            self.assertEqual(dispatch["source"], driver.files(self.root / "timed/work"))
            mounts = controller.call_args.kwargs["extra_args"]
            self.assertTrue(any(value.endswith(":/work/check:ro") for value in mounts))
            checkpoint["checkTiming"]["check"] = "changed"
            with self.assertRaisesRegex(ValueError, "timing overlay"):
                attempt("drift")
            self.assertEqual(controller.call_count, 1)

    def test_check_timing_receipt(self):
        """Keep inner status and duration even when the outer command took longer and succeeded."""
        trace = self.root / "events.jsonl"
        command = dict(type="commandExecution", startedAtMs=1700000000000, completedAtMs=1700000002000,
                       durationMs=2000, exitCode=0)
        trace.write_text(json.dumps(dict(method="item/completed", params=dict(item=command))) + "\n")
        data = b"start 7 1700000000010 1.01 -\nend 7 1700000000120 1.12 17\n"
        with patch.object(driver.check_timing, "collect", return_value=data):
            row, = driver.check_windows("host", trace)["invocations"]
            self.assertEqual((row["exitCode"], row["durationMs"], row["commandIndex"]), (17, 110, 1))
        command.update(command="./check || true", startedAtMs=1700000000070)
        trace.write_text(json.dumps(dict(method="item/completed", params=dict(item=command))) + "\n")
        with patch.object(driver.check_timing, "collect", return_value=data):
            row, = driver.check_windows("host", trace)["invocations"]
            self.assertIsNone(row["commandIndex"])
            self.assertEqual(row["exitCommandIndex"], 1)
            self.assertNotIn("command", row)
        with patch.object(driver.check_timing, "collect", return_value=b"invalid"):
            self.assertEqual(driver.check_windows("host", trace)["kind"], "unavailable")

    def test_pinned_dispatch_rejects_drift_before_inference(self):
        """Reject changes to the model packet or execution binary before opening a controller."""
        arm = "conventional"
        binary = self.root / "exec"
        binary.write_bytes(b"binary")
        (self.root / arm / "work").mkdir(parents=True)
        seed = self.root / "evidence" / arm
        seed.mkdir(parents=True)
        driver.record(seed / "checkpoint.json", dict(source={}, databaseSha256="test"))
        packet = self.root / "task.md"
        packet.write_text("original")
        pins = self.root / "pins.json"

        def attempt(name, *, pinned=True):
            """Build a real dispatch with the controller intercepted before process creation."""
            asyncio.run(driver.author(arm, self.root, binary, self.root / name, None, None,
                                      stage=self.root, dispatch_pins=pins if pinned else None))

        with patch.object(driver.subprocess, "check_output", return_value="stable"), patch.object(
                driver, "controller", side_effect=RuntimeError("intercepted")) as controller:
            with self.assertRaisesRegex(RuntimeError, "intercepted"):
                attempt("initial", pinned=False)
            dispatch = (self.root / "initial/dispatch.json").read_bytes()
            driver.record(pins, dict(execServer=hashlib.sha256(binary.read_bytes()).hexdigest(),
                                     dispatchSha256={arm: hashlib.sha256(dispatch).hexdigest()}))
            with self.assertRaisesRegex(RuntimeError, "intercepted"):
                attempt("matched")
            packet.write_text("changed")
            with self.assertRaisesRegex(ValueError, "dispatch.json"):
                attempt("drift")
            binary.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "exec"):
                attempt("different-server")
            self.assertEqual(controller.call_count, 2)

    def test_expiry_and_forecast_do_not_replace_each_other(self):
        """Keep provider roles separate and pass logical replication through to PostgreSQL."""
        with patch.object(driver, "vendor") as vendor, patch.object(driver, "predictor") as forecast:
            with self.services({"logicalReplication": True}, partner=True, expiry=True,
                               payment=True, forecast=True):
                self.assertTrue(self.database.call_args.kwargs["logical"])
                self.assertEqual(vendor.call_count, 2)
                vendor.assert_any_call("host", self.root / "provider-ledger.json", initial=None, expiry=True)
                vendor.assert_any_call("host", self.root / "payment-ledger.json", payment=True, initial=None, settlement=False)
                forecast.assert_called_once_with("host", self.root / "forecast-ledger.json")

    def test_settlement_requires_verified_payment_history(self):
        """Restore authorizations only for settlement and reject changed bytes before processor startup."""
        history = self.root / "payment-ledger.json"
        history.write_text('[["original"]]')
        checkpoint = {"paymentSha256": hashlib.sha256(history.read_bytes()).hexdigest()}
        with patch.object(driver, "vendor") as vendor:
            with self.services(checkpoint, payment=True):
                vendor.assert_called_once_with("host", history, payment=True, initial=history, settlement=True)
            history.write_text("[]")
            with self.assertRaisesRegex(ValueError, "digest"):
                with self.services(checkpoint, payment=True):
                    self.fail("Changed payment ledger was accepted")
            self.assertEqual(vendor.call_count, 1)

    def test_bad_history_prevents_dispatch(self):
        """Do not start any service for an untrusted broker archive or a missing Cosmos fixture."""
        (self.root / "broker.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "topic archive"):
            with self.services({"brokerSha256": "wrong"}):
                self.fail("Bad archive accepted")
        with self.assertRaisesRegex(ValueError, "fixture tool"):
            with self.services({"cosmosSha256": "digest"}):
                self.fail("Missing fixture accepted")
        self.database.assert_not_called()

    def test_startup_failure_unwinds_services(self):
        """A late fixture failure must release started services and skip final capture."""
        history = b'{"records": [], "groups": {}}'
        (self.root / "broker.json").write_bytes(history)
        checkpoint = dict(brokerSha256=hashlib.sha256(history).hexdigest(),
                          brokerTopic="warehouse-reservations", cosmosSha256="digest")
        with patch.object(driver, "warehouse_broker") as broker, patch.object(
                driver, "warehouse_cosmos", side_effect=RuntimeError("restore failed")):
            with self.assertRaisesRegex(RuntimeError, "restore failed"):
                with self.services(checkpoint, cosmos_tool=self.root):
                    self.fail("Dispatch attempted")
            broker.assert_called_once_with("host", history=json.loads(history))
            broker.return_value.__exit__.assert_called_once()
            self.database.return_value.__exit__.assert_called_once()
            self.assertFalse((self.root / "broker-records.json").exists())

    def test_automatic_output_limit(self):
        """Preserve exit status and the full log while bounding large merged output."""
        script = Path(__file__).with_name("bounded_output.sh")
        for size in (6000, 14000):
            result = subprocess.run(["bash", str(script), "--participant-bash", "-s"],
                                    input=f"head -c {size} /dev/zero | tr '\\000' x >&2; exit 13",
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 13)
            self.assertLessEqual(len(result.stdout), driver.output_policy()["limitBytes"])
            self.assertFalse(result.stderr)
            if size == 6000:
                self.assertEqual(result.stdout, "x" * size)
            else:
                log = Path(result.stdout.split("Full output in ")[1].split("]")[0])
                self.assertTrue(log.match("/tmp/shell.*"))
                try:
                    self.assertEqual(log.read_text(), "x" * size)
                finally:
                    log.unlink()

    def test_freeze_needs_explicit_source_only_after_snapshot_failure(self):
        """Preserve finished code and usage without manufacturing a resumable application checkpoint."""
        source = self.root / "input"
        source.mkdir()
        session = self.root / "completed"
        (session / "work").mkdir(parents=True)
        (session / "dispatch.json").write_text('{"source": {}}')
        (session / "session.json").write_text('{"stop": "completed"}')
        (session / "events.jsonl").touch()
        (session / "work/application.cs").write_text("class Application {}")
        with self.assertRaises(FileNotFoundError):
            freeze(source, session, self.root / "full")
        frozen = self.root / "source-only"
        freeze(source, session, frozen, source_only=True)
        self.assertIn("+class Application {}", (frozen / "submission.patch").read_text())
        self.assertFalse((frozen / "checkpoint.json").exists())
        self.assertFalse((frozen / "database.dump").exists())
        self.assertEqual((session / "session.json").read_bytes(), (frozen / "session.json").read_bytes())

    def test_freeze_retains_all_service_outputs(self):
        """Every optional service artifact survives a freeze without changing participant files."""
        source = self.root / "source"
        source.mkdir()
        session = self.root / "session"
        (session / "work").mkdir(parents=True)
        (session / "dispatch.json").write_text('{"source": {}}')
        for name in ("events.jsonl", "session.json", "checkpoint.json", "grade.json", "database.dump"):
            (session / name).touch()
        artifacts = ("search.tar.gz", "planner-transcript.jsonl", "provider-ledger.json",
                     "payment-ledger.json", "forecast-ledger.json", "broker-records.json", "cosmos.json.gz")
        for name in artifacts:
            (session / name).write_bytes(name.encode())
        frozen = self.root / "frozen"
        freeze(source, session, frozen)
        for name in artifacts:
            self.assertEqual((frozen / name).read_bytes(), name.encode())
        self.assertEqual((frozen / "submission.patch").read_bytes(), b"")

    def test_freeze_replays_missing_line_endings(self):
        """Git must preserve missing final newlines and distinguish empty files from absent ones."""
        source = self.root / "source"
        source.mkdir()
        session = self.root / "session"
        work = session / "work"
        work.mkdir(parents=True)
        (source / "a").write_bytes(b"old")
        (source / "removed empty").touch()
        (work / "quoted \"empty\"").touch()
        (work / "a").write_bytes(b"changed")
        (work / "b").write_bytes(b"new\nlast")
        (session / "dispatch.json").write_text(json.dumps(dict(source=driver.files(source))))
        for name in ("events.jsonl", "session.json", "checkpoint.json", "grade.json", "database.dump"):
            (session / name).touch()
        frozen = self.root / "frozen"
        freeze(source, session, frozen)
        subprocess.run(["git", "apply", str(frozen / "submission.patch")], cwd=source, check=True)
        self.assertEqual(driver.files(source), driver.files(work))


class RefreshTests(unittest.IsolatedAsyncioTestCase):
    """Exercise a second refresh with a stale response on the control mount."""

    async def test_acknowledge_after_publish(self):
        """A participant can wait on its request without deleting the previous result."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            request = root / "request"
            result = root / "result"
            result.write_text("old")
            request.touch()

            def check_pending(*args):
                """The old response must never look complete while the export runs."""
                self.assertTrue(request.exists())
                self.assertEqual(result.read_text(), "old")

            with patch.object(driver, "refresh", side_effect=check_pending):
                watcher = asyncio.create_task(driver.refresh_requests(root, root, root, root))
                try:
                    async with asyncio.timeout(3):
                        while request.exists():
                            await asyncio.sleep(0.02)
                    self.assertEqual(result.read_text(), "Ready\n")
                finally:
                    watcher.cancel()
                    await asyncio.gather(watcher, return_exceptions=True)


class HostShutdownTests(unittest.TestCase):
    """Exercise the disposal script with a simulated worker and no real signals."""

    def test_runtime_and_site_launch(self):
        """Keep Node's entry point and use the selected partner port for readiness and cleanup."""
        with patch("grade_release.command") as command:
            command.return_value.returncode = 0
            with serve("test", runtime=node("dist/server.js", "/node_modules")):
                pass
            self.assertEqual(command.call_args_list[0].args[5:], ("/tmp/web", "node", "dist/server.js"))
            command.reset_mock()
            with serve("test", port=5091, site="west"):
                pass
            launch, ready, cleanup = command.call_args_list
            self.assertEqual(launch.args[5], "/tmp/web-5091")
            self.assertEqual(launch.args[-4:], ("--urls", "http://127.0.0.1:5091", "--PartnerSite", "west"))
            self.assertIn("127.0.0.1:5091/", ready.args[-1])
            self.assertEqual(cleanup.args[-1], launch.args[5])

    def test_upgrade_assembly(self):
        """Run the selected historical DLL on .NET and reject it on a Node host."""
        with patch("grade_release.command") as command:
            command.return_value.returncode = 0
            with serve("test", dll="previous/Fulfillment.Application.dll"):
                pass
            self.assertEqual(command.call_args_list[0].args[6:], (
                "dotnet", "previous/Fulfillment.Application.dll", "--urls", "http://127.0.0.1:5088"))
            command.reset_mock()
            with self.assertRaises(ValueError), serve("test", runtime=node("dist/server.js", "/node_modules"),
                                                    dll="previous/Fulfillment.Application.dll"):
                self.fail("A Node host cannot launch a .NET upgrade")
            command.assert_not_called()

    def test_worker_shutdown(self):
        """An ignored TERM triggers KILL while an already exited worker needs no further signal."""
        with patch("grade_release.command") as command:
            command.return_value.returncode = 0
            with self.assertRaisesRegex(AssertionError, "case failed"), serve("test"):
                raise AssertionError("case failed")
        cleanup = command.call_args
        self.assertEqual(cleanup.kwargs["timeout"], 15)
        # Simulate the recorded PID and process state entirely in the child shell.
        script = """
            cat() { echo 123; }
            grep() { return 1; }
            sleep() { :; }
            kill() {
                case "$1" in
                    -0) test "$state" = running ;;
                    -KILL) echo forced; state=gone ;;
                    *) echo term; state="$after_term" ;;
                esac
            }
        """
        for state, expected in (("gone", ["term"]), ("running", ["term", "forced"])):
            with self.subTest(state=state):
                result = subprocess.run(["sh", "-c", script + cleanup.args[3], *cleanup.args[4:]], text=True,
                                        env={"after_term": state}, capture_output=True, check=True, timeout=2)
                self.assertEqual(result.stdout.splitlines(), expected)
