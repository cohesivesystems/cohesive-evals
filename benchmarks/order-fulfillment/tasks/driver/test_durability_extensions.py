"""Check the current Cohesive default, caller controls and shared-stock diagnostic evidence offline."""
from itertools import combinations, product
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import caller_audit
import concurrency_audit as contention
import matched_durability as driver
import matched_report
import shared_stock
from cohesive_evals.evidence import read_json, sha


class FixtureTests(unittest.TestCase):
    """Exercise CLI selection and audit dispatch without starting author turns."""

    def test_default_and_comparator(self):
        """Verify the compact default, explicit overrides and historical guides-only comparator."""
        for switches, example, supplement in (([], True, "compact"), (["--guides-only"], False, None),
                                              (["--experiment", "control"], True, None),
                                              (["--experiment", "combined"], True, "combined")):
            with self.subTest(switches=switches), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                checkpoint = root / "evidence/cohesive/checkpoint.json"
                checkpoint.parent.mkdir(parents=True)
                driver.record(checkpoint, {})
                with (patch.object(sys, "argv", ["driver", "cohesive", "claude", tmp, *switches]),
                      patch.object(driver, "supplement") as apply_inputs,
                      patch.object(driver, "dotnet_stage", return_value=root),
                      patch.object(driver, "expose_guides") as expose,
                      patch.object(driver, "author") as author):
                    driver.main()
                author.assert_awaited_once()
                if supplement:
                    apply_inputs.assert_called_once_with(root.resolve(), supplement)
                else:
                    apply_inputs.assert_not_called()
                self.assertEqual(read_json(checkpoint)["recoveryHostSha256"], sha(driver.RECOVERY_HOST))
                expose.assert_called_once_with(root.resolve(), retention=True, observer=True, fixed_core=True,
                                               policies=True, example=example, concurrency=True)
                self.assertEqual((root / "task.md").read_text(), driver.concurrency_packet())
                self.assertNotIn("sequential independent intents", driver.concurrency_packet())

    def test_host_pin(self):
        """Reject missing or changed observer pins on either side of a fresh dispatch."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = root / "stage/evidence/cohesive"
            seed.mkdir(parents=True)
            (root / "session").mkdir()
            dispatch = read_json(driver.EFFICIENCY / "compact/claude1/dispatch.json")
            pin = sha(driver.RECOVERY_HOST)
            dispatch["recoveryHostSha256"] = pin
            driver.record(root / "session/dispatch.json", dispatch)
            with patch.object(driver, "assess") as assess:
                for digest in (None, "changed", pin):
                    checkpoint = dict(source=dispatch["source"])
                    if digest:
                        checkpoint["recoveryHostSha256"] = digest
                    driver.record(seed / "checkpoint.json", checkpoint)
                    args = ("cohesive", root, root / "grade", None, Path("claude"))
                    if digest == pin:
                        driver.evaluate(*args, observer=True, policies=True)
                        self.assertTrue(assess.call_args.kwargs["grader"].keywords["current_host"])
                    else:
                        with self.assertRaisesRegex(ValueError, "Recovery observer"):
                            driver.evaluate(*args, observer=True, policies=True)

    def test_failure_snapshot(self):
        """A failed reader must leave the ledger intact and exclude diagnostic log contents."""
        with (patch("recovery.ledger", return_value={"available": 5}),
              patch("native_history.verified_feed", return_value=Path("packages")),
              patch("native_history.durable_runs", side_effect=RuntimeError("private log"))):
            facts = driver.failure_snapshot("host", "db", Path("work"), {})
        self.assertEqual(facts, dict(ledger={"available": 5}, collectionError="RuntimeError"))

    def test_observer_qualification(self):
        """Reconcile both registration styles against frozen assemblies and all original hooks."""
        for path in (driver.EFFICIENCY / "diagnostics").glob("*.json"):
            with self.subTest(path=path):
                previous = read_json(path)
                entry = read_json(driver.RECOVERY_HOST.parent / path.name)
                for key in ("session", "patchSha256", "dispatchSha256"):
                    self.assertEqual(entry[key], previous[key])
                result = entry["result"]
                original = previous["replays"][0]
                self.assertEqual(result["applicationSha256"], original["applicationSha256"])
                hooks = original["observer"].copy()
                hooks["tests/Fulfillment.TestHost/Program.cs"] = sha(driver.RECOVERY_HOST)
                self.assertEqual(result["observer"], hooks)
                score = matched_report.recovery_score(result)
                if entry["session"] == "compact/claude2":
                    # Wrong public error bodies must still fail under the new observer.
                    grade = read_json(driver.EFFICIENCY / entry["session"] / "grade.json")
                    self.assertEqual(score, matched_report.recovery_score(grade))
                    self.assertEqual([c["detail"] for c in result["cases"]], [c["detail"] for c in grade["cases"]])
                    captured = next(c for c in result["cases"] if c["point"] == "after-admission-commit")
                    self.assertTrue(captured["afterFailure"]["runs"])
                else:
                    self.assertEqual(score["passed"], 11)

    def test_admission_timing(self):
        """Ensure every delay was run with the old observer and excluded from scored schedules."""
        for name in ("gpt", "claude"):
            trial = read_json(driver.RECOVERY_HOST.parent / f"{name}-delay.json")
            folder = driver.EFFICIENCY / trial["session"]
            original = read_json(folder / "grade.json")
            self.assertEqual(trial["dispatchSha256"], sha(folder / "dispatch.json"))
            self.assertEqual(trial["patchSha256"], sha(folder / "submission.patch"))
            replay, = trial["replays"]
            for key in ("observer", "applicationSha256"):
                self.assertEqual(replay[key], original[key])
            self.assertEqual([c["delayMs"] for c in replay["cases"]], [50, 100, 150, 200, 250, 300] * 3)
            for case in replay["cases"]:
                self.assertEqual(case["point"], "after-admission-commit")
                self.assertFalse(case["acknowledgedBeforeRestart"])
                self.assertEqual(case["kind"], "passed")
            with self.assertRaisesRegex(ValueError, "Incomplete recovery"):
                matched_report.recovery_score(replay)

    def test_archive_selection(self):
        """Historical tasks keep their original inputs and do not gain new scores on replay."""
        for folder, current in ((driver.EXAMPLE.parent / "guides-claude", None),
                                (driver.POLICIES / "example-claude1", None),
                                (driver.POLICIES / "example-claude1", driver.caller_packet),
                                (driver.POLICIES / "example-claude1", driver.concurrency_packet)):
            with self.subTest(folder=folder, current=current), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                dispatch = read_json(folder / "dispatch.json")
                if current:
                    dispatch["packet"] = dispatch["packet"].replace(
                        driver.POLICY.prompt(driver.observer_packet()), driver.POLICY.prompt(current()))
                concurrent = current is driver.concurrency_packet
                if concurrent:
                    dispatch["source"].update(read_json(driver.CONCURRENCY / "source.json"))
                seed = root / "stage/evidence/cohesive"
                seed.mkdir(parents=True)
                (root / "session").mkdir()
                driver.record(seed / "checkpoint.json", dict(source=dispatch["source"]))
                driver.record(root / "session/dispatch.json", dispatch)
                with (patch.object(sys, "argv", ["driver", "cohesive", "claude", tmp, "--grade-to", str(root / "out")]),
                      patch.object(driver, "assess") as assess):
                    driver.main()
                self.assertIs(assess.call_args.kwargs["caller_audit"], caller_audit.audit if current else None)
                self.assertIs(assess.call_args.kwargs["concurrency_audit"], contention.audit if concurrent else None)
                self.assertEqual(assess.call_args.kwargs["grader"].keywords["concurrency"], concurrent)
                self.assertTrue(assess.call_args.kwargs["grader"].keywords["observer"])
                self.assertFalse(assess.call_args.kwargs["grader"].keywords["current_host"])


    def test_cross_stack_task_selection(self):
        """Select the concurrency audit only on the expanded task, keeping historical grades intact."""
        for arm in (*driver.ARMS, "conventional"):
            for expanded in (False, True):
                with self.subTest(arm=arm, expanded=expanded), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    dispatch = matched_report.concurrency_dispatch(arm, "claude",
                                                                  matched_report.folder_for(arm, "claude", 2))
                    if not expanded:
                        dispatch["packet"] = dispatch["packet"].replace(
                            driver.POLICY.prompt(driver.concurrency_packet(arm)),
                            driver.POLICY.prompt(driver.packet(arm)))
                    (root / "session").mkdir()
                    driver.record(root / "session/dispatch.json", dispatch)
                    with patch.object(driver, "assess") as assess:
                        driver.evaluate(arm, root, root / "evidence", dispatch.get("temporalImage"), Path("claude"))
                    self.assertIs(assess.call_args.kwargs["concurrency_audit"],
                                  contention.audit if expanded else None)
                    self.assertIsNone(assess.call_args.kwargs["caller_audit"])

    def test_same_admission_exercise(self):
        """All five conditions receive the same grade contract and retain their engine instructions."""
        for arm in (*driver.ARMS, *driver.DOTNET_ARMS):
            task = driver.concurrency_packet(arm)
            self.assertNotIn("sequential independent intents", task)
            self.assertEqual(task.split("Concurrency contract v1")[1],
                             driver.concurrency_packet().split("Concurrency contract v1")[1])
            self.assertEqual("Failure injection v2" in task, arm != "cohesive")


class CallerTests(unittest.TestCase):
    """Verify denied and permitted paths separately from the single-caller recovery score."""

    def test_denial_leak(self):
        """Reject a denied request that still discloses a receipt in the response body."""
        client = Mock()
        client.request.return_value = (403, {"error": {"resultUrl": "/fulfillment/results/private"}})
        with self.assertRaisesRegex(AssertionError, "reader-cannot-admit-redacted"):
            caller_audit.check(client, None, [])

    def test_denied_writer(self):
        """A blanket deny rule cannot satisfy the schedule by rejecting every request."""
        client = Mock()
        client.request.return_value = (403, None)
        blank = dict(status="Draft", available=5, rows=[])
        with patch.object(caller_audit.recovery, "ledger", return_value=blank):
            with self.assertRaisesRegex(AssertionError, "writer-admits"):
                caller_audit.check(client, None, [])

    def test_frozen_callers(self):
        """Bind every outcome to its exact submission, dispatch and isolated test host."""
        outcomes = {}
        for folder in sorted(driver.POLICIES.glob("*/dispatch.json")):
            name = folder.parent.name
            row = read_json(caller_audit.REPORT / f"{name}.json")
            self.assertEqual(row["dispatchSha256"], sha(folder))
            self.assertEqual(row["patchSha256"], sha(folder.parent / "submission.patch"))
            self.assertEqual(row["observer"]["tests/Fulfillment.TestHost/Program.cs"],
                             sha(caller_audit.REPORT / "Program.cs"))
            checks = {check["name"]: check for check in row["checks"]}
            if row["kind"] == "passed":
                self.assertTrue(all(check["passed"] for check in checks.values()))
                for phase in ("initial", "restart"):
                    for key in ("reader-result", "writer-terminal-read", "reader-cannot-replay", "writer-replay",
                                "unprivileged-cannot-read", "conflict-private", "both-read", "ledger"):
                        self.assertIn(f"{phase}-{key}", checks)
                self.assertEqual(checks["writer-admits"]["status"], 202)
            else:
                self.assertEqual(row["kind"], "behavior")
                self.assertFalse(checks[row["failure"]]["passed"])
                outcomes[name] = row["failure"]
        self.assertEqual(outcomes, {"example-claude3": "reader-cannot-admit", "guides-gpt1": "writer-admits"})

    def test_read_negative_control(self):
        """Removing only the result requirement must fail the writer-only poll."""
        row = read_json(caller_audit.REPORT / "omit-read.json")
        self.assertEqual(row["patchSha256"], sha(shared_stock.SOURCE / "submission.patch"))
        self.assertEqual(row["mutationSha256"], sha(caller_audit.REPORT / "omit-read.patch"))
        self.assertEqual(row["failure"], "initial-writer-cannot-read")
        self.assertNotEqual(row["checks"][-1]["status"], 403)


class StockTests(unittest.TestCase):
    """Confirm the diagnostic controls and independently check all committed effects."""

    def test_missing_effect(self):
        """Even a complete set of successful responses cannot hide a missing stock debit."""
        results = {i: (200, dict(status="Submitted", outcome="ReservedAndSubmitted")) for i in range(12)}
        ledger = dict(stock={"big": 1000}, rows=[[f"o{i}", "big", i + 1] for i in range(12)],
                      submitted=[f"o{i}" for i in range(12)])
        self.assertFalse(shared_stock.reconcile(results, ledger, "shared")["conserved"])
        ledger["stock"]["big"] = 922
        self.assertEqual(shared_stock.reconcile(results, ledger, "shared")["kind"], "passed")

    def test_storage_digest_before_overlay(self):
        """Reject changed package bytes before editing the restored application."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(driver, "STORAGE", Path(tmp)):
            root = Path(tmp)
            driver.record(root / "dependency-manifest.json",
                          dict(packages=[dict(file="storage.nupkg", sha256="0" * 64)]))
            (root / "storage.nupkg").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                driver.install_storage(root / "work")
            self.assertFalse((root / "work").exists())

    def test_submitted_suite_skips_diagnostic_patch(self):
        """Keep the full author program and original storage version by default."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "result"
            with (patch.object(shared_stock, "restore", return_value=(root, None, None)),
                  patch.object(shared_stock.subprocess, "run") as command,
                  patch.object(shared_stock, "dotnet_grade", return_value=dict(kind="timeout")) as grade,
                  patch("builtins.print")):
                shared_stock.run_submitted(output, refresh=False)
            command.assert_not_called()
            self.assertTrue(grade.call_args.kwargs["tests"])
            self.assertEqual(read_json(output / "submitted.json"), dict(kind="timeout"))

    def test_stock_matrix(self):
        """Require every factor combination and a matching ledger, including terminal failures."""
        for report in (shared_stock.REPORT, shared_stock.REFRESH):
            with self.subTest(report=report):
                self.check_stock_matrix(report)

    def check_stock_matrix(self, report):
        """Compare the archived outcomes under identical inputs and verify each SDK pin."""
        refresh = report == shared_stock.REFRESH
        if refresh:
            manifest = read_json(report / "dependency-manifest.json")
            package, = manifest["packages"]
            self.assertEqual(package["sha256"], sha(report / package["file"]))
            self.assertIn(manifest["sourceRevision"][:8], package["file"])
            self.assertIn(manifest["dependencyRevision"][:8], (report / "pinned.targets").read_text())
            paths = [line[6:] for line in (report / "storage.patch").read_text().splitlines()
                     if line.startswith("+++ b/")]
            self.assertEqual(paths, ["src/Fulfillment.Application/Fulfillment.Application.csproj",
                                     "src/Fulfillment.Application/packages.lock.json",
                                     "tests/Fulfillment.TestHost/packages.lock.json"])
            suite = read_json(report / "submitted.json")
            self.assertEqual(suite["storage"], manifest)
            self.assertEqual(suite["storagePatchSha256"], sha(report / "storage.patch"))
            self.assertEqual((suite["kind"], suite["exitCode"]), ("passed", 0))
        for name, turns in (("results", 3), ("observer", 1)):
            row = read_json(report / f"{name}.json")
            if refresh:
                self.assertEqual(row["storage"], manifest)
                self.assertEqual(row["storagePatchSha256"], sha(report / "storage.patch"))
            self.assertEqual(row["patchSha256"], sha(shared_stock.SOURCE / "submission.patch"))
            self.assertEqual(row["testPatchSha256"], sha(shared_stock.REPORT / "test.patch"))
            schedules = ["overlap", "sequential"]
            if name == "observer":
                self.assertEqual(row["observerSha256"], sha(shared_stock.REPORT / "Program.cs"))
                schedules = ["overlap"]
            expected = list(product(range(1, turns + 1), ["shared", "distinct"], schedules, ["yes", "no"]))
            self.assertEqual([(c["turn"], c["bucket"], c["schedule"], c["restart"]) for c in row["cases"]], expected)
            for case in row["cases"]:
                failed = {f["index"] for f in case["failures"]}
                self.assertEqual(bool(failed), not refresh and case["bucket"] == "shared"
                                 and case["schedule"] == "overlap")
                self.assertEqual(case["kind"], "behavior" if failed else "passed")
                for failure in case["failures"]:
                    self.assertEqual((failure["status"], failure["body"]), (500, {"code": "ExecutionFailed"}))
                self.assertTrue(case["conserved"])
                ledger = case["ledger"]
                successes = [i for i in range(12) if i not in failed]
                self.assertEqual(sorted(ledger["submitted"]), sorted(f"o{i}" for i in successes))
                stock = ({"big": 1000 - sum(i + 1 for i in successes)} if case["bucket"] == "shared"
                         else {f"item{i}": 1000 - (i + 1 if i in successes else 0) for i in range(12)})
                self.assertEqual(ledger["stock"], stock)
                self.assertEqual(sorted(ledger["rows"]), sorted(
                    [f"o{i}", "big" if case["bucket"] == "shared" else f"item{i}", i + 1] for i in successes))
                if name == "observer":
                    self.assertEqual(len(case["transitionFailures"]), len(failed))
                    for detail in case["transitionFailures"]:
                        self.assertIn("fulfillment/reserve storage.entityTransition.operation.concurrency.conflict", detail)


class ConcurrencyTests(unittest.TestCase):
    """Reject invalid winner choices and replay effects independently from the author."""

    def test_scarcity(self):
        """Accept every legal pair while rejecting lost debits, overcommit and extra reservations."""
        for pair in combinations("abcdef", 2):
            replies = {key: contention.SUCCESS if key in pair else contention.REJECTED for key in "abcdef"}
            facts = dict(stock={"stock": 1}, rows=[[key, "stock", 2] for key in pair],
                         orders={key: "Submitted" if key in pair else "Draft" for key in "abcdef"})
            self.assertEqual(contention.verify(5, replies, facts), list(pair))
        for name, change in (("stock-balance", dict(stock={"stock": -1})),
                             ("reservations", dict(rows=facts["rows"] + [["a", "stock", 2]])),
                             ("order-states", dict(orders=dict(facts["orders"], a="Submitted")))):
            with self.assertRaisesRegex(AssertionError, name):
                contention.verify(5, replies, dict(facts, **change))
        for key, value in (("a", contention.SUCCESS), ("f", contention.REJECTED)):
            with self.assertRaisesRegex(AssertionError, "winner-count"):
                contention.verify(5, dict(replies, **{key: value}), facts)
        with self.assertRaisesRegex(AssertionError, "terminal-a"):
            contention.verify(5, dict(replies, a=(500, {"code": "ExecutionFailed"})), facts)

    def test_inherited_shipping_state(self):
        """The inherited Packed order must remain untouched in all TypeScript arms."""
        keys = "abcdef"
        replies = {key: contention.SUCCESS for key in keys}
        facts = dict(stock={"stock": 0}, rows=[[key, "stock", 2] for key in keys],
                     orders=dict.fromkeys(keys, "Submitted"))
        self.assertEqual(contention.verify(12, replies, facts), list(keys))
        with self.assertRaisesRegex(AssertionError, "order-states"):
            contention.verify(12, replies, facts, inherited=True)
        facts["orders"]["legacy"] = "Packed"
        self.assertEqual(contention.verify(12, replies, facts, inherited=True), list(keys))
        facts["orders"]["legacy"] = "Submitted"
        with self.assertRaisesRegex(AssertionError, "order-states"):
            contention.verify(12, replies, facts, inherited=True)

    def test_colliding_receipts(self):
        """A candidate cannot reuse one result URL for all orders."""
        client = Mock()
        client.post.return_value = (202, dict(operationId="same", resultUrl="/fulfillment/results/same"))
        with self.assertRaisesRegex(AssertionError, "unique-receipts"):
            contention.admit(client)

    def test_frozen_contention(self):
        """Reconcile the full paired archive without selecting a particular winning order."""
        sessions = sorted(folder.parent.name for folder in driver.POLICIES.glob("*/dispatch.json"))
        self.assertEqual(len(sessions), 12)
        for variant in ("original", "refresh"):
            folder = contention.REPORT / variant
            self.assertEqual(sorted(path.stem for path in folder.glob("*.json")), sessions)
            for name in sessions:
                result = read_json(folder / (name + ".json"))
                source = driver.POLICIES / name
                self.assertEqual(result["patchSha256"], sha(source / "submission.patch"))
                self.assertEqual(result["dispatchSha256"], sha(source / "dispatch.json"))
                if variant == "refresh":
                    self.assertEqual(result["storage"], read_json(driver.STORAGE / "dependency-manifest.json"))
                    self.assertEqual(result["storagePatchSha256"], sha(driver.STORAGE / "storage.patch"))
                    self.assertEqual(result["kind"], "passed")
                else:
                    self.assertNotIn("storage", result)
                self.assertEqual([case["initial"] for case in result["cases"]], [12, 5])
                self.assertEqual(result["kind"], "passed" if all(case["kind"] == "passed"
                                 for case in result["cases"]) else "behavior")
                for case in result["cases"]:
                    self.assertEqual(set(case["receipts"]), set("abcdef"))
                    self.assertEqual(len({r["operationId"] for r in case["receipts"].values()}), 6)
                    if variant == "original" and name == "example-gpt1" and case["initial"] == 12:
                        self.assertEqual((case["kind"], case["failure"]), ("behavior", "deadline-a"))
                        self.assertNotIn("results", case)
                        continue
                    replies = {key: tuple(value) for key, value in case["results"].items()}
                    if case["kind"] == "behavior":
                        with self.assertRaisesRegex(AssertionError, case["failure"]):
                            contention.verify(case["initial"], replies, case["ledger"])
                    else:
                        self.assertEqual(case["kind"], "passed")
                        self.assertEqual(case["winners"], contention.verify(case["initial"], replies, case["ledger"]))
                        self.assertEqual(case["afterReplay"], case["ledger"])

    def test_current_observer_locks(self):
        """Both independent observers must use the Storage lock verified by the cold build."""
        smoke = read_json(driver.CONCURRENCY / "smoke.json")
        self.assertEqual(smoke["patchSha256"], sha(driver.POLICIES / "example-claude1/submission.patch"))
        self.assertEqual(smoke["echo"]["exitCode"], 0)
        self.assertEqual(smoke["echo"]["source"], driver.files(driver.POLICIES / driver.EXAMPLE.name))
        self.assertEqual(smoke["concurrency"]["kind"], "passed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            driver.prepare_observer(root, core_replay=True, policies=True)
            lock = driver.OBSERVER_PROJECT / "packages.lock.json"
            driver.subprocess.run(["git", "apply", f"--include={lock}", str(driver.STORAGE / "storage.patch")],
                                  cwd=root, check=True)
            for grade in ("grade", "caller"):
                self.assertEqual(smoke[grade]["kind"], "passed")
                self.assertEqual(smoke[grade]["observer"][str(lock)], sha(root / lock))


class PreviewTests(unittest.TestCase):
    """Reconcile the ten new grades with their immutable inputs and independent ledgers."""

    def test_concurrency_preview(self):
        """Keep scores, service histories, usage, and rendered links in sync with the archived turns."""
        root = matched_report.PREVIEW
        rows = matched_report.concurrency_trials()
        self.assertEqual(len(rows), 10)
        self.assertEqual(read_json(root / "sessions.json"), rows)
        self.assertEqual((root / "results.md").read_text(), matched_report.concurrency_table(rows))
        for row in rows:
            folder = root / row["session"]
            with self.subTest(session=row["session"]):
                history = read_json(folder / "native.json")
                for case in history.get("cases", {}).values():
                    if "runs" in case:
                        self.assertFalse(case["baseline"])
                        self.assertEqual(matched_report.classify(case["runs"]), case["kind"])
                for case in read_json(folder / "concurrency.json").get("cases", []):
                    if case.get("kind") != "passed":
                        continue
                    self.assertEqual(set(case["receipts"]), set("abcdef"))
                    self.assertEqual(len({r["operationId"] for r in case["receipts"].values()}), 6)
                    replies = {key: tuple(value) for key, value in case["results"].items()}
                    winners = contention.verify(case["initial"], replies, case["ledger"],
                                                inherited=row["arm"] in driver.ARMS)
                    self.assertEqual(case["winners"], winners)
                    self.assertEqual(case["afterReplay"], case["ledger"])

    def test_supplementary_history(self):
        """Keep the follow-up tied to the conventional Claude submission outside its score."""
        root = matched_report.PREVIEW
        digest = sha(root / "conventional/claude/submission.patch")
        for name in ("continuous", "early", "restart"):
            data = read_json(root / "diagnostics" / f"{name}.json")
            self.assertEqual(data["patchSha256"], digest)
            final = data["observations"][-1]
            self.assertEqual(len(final["runs"]), 6)
            if name == "restart":
                self.assertGreater(final["atSeconds"], 120)
                self.assertEqual(final["statuses"]["e"], 202)
                self.assertEqual(final["ledger"]["stock"], {"stock": 2})
                running, = (run for run in final["runs"] if run["status"] == "Running")
                self.assertEqual(running["activities"], [dict(id=0, name="ReserveActivity", completed=False)])


class RepeatTests(unittest.TestCase):
    """Verify all fresh repeats, the stronger first-turn audits and the isolated suite control."""

    def test_cohesive_test_restore(self):
        """The experiment changes one test reference and preserves the original test failure."""
        folder = matched_report.REPEATS / "diagnostics"
        source = matched_report.PREVIEW / "cohesive/gpt"
        original = read_json(folder / "original.json")
        updated = read_json(folder / "framework.json")
        for result in (original, updated):
            self.assertEqual(result["patchSha256"], sha(source / "submission.patch"))
        self.assertEqual(original["kind"], "build")
        self.assertIn("Microsoft.Extensions.Logging.Abstractions", original["output"])
        self.assertEqual(updated["kind"], "passed")
        changes = [line for line in (folder / "framework.patch").read_text().splitlines()
                   if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]
        self.assertEqual(changes, ['+    <FrameworkReference Include="Microsoft.AspNetCore.App" />'])

    def test_repeated_contention(self):
        """Require three distinct verified observations per pairing with independent ledger checks."""
        root = matched_report.REPEATS
        rows = matched_report.repeated_contention()
        self.assertEqual(read_json(root / "sessions.json"), rows)
        self.assertEqual((root / "results.md").read_text(), matched_report.repeated_table(rows))
        self.assertEqual([(r["arm"], r["provider"], r["turn"]) for r in rows],
                         list(product(matched_report.STACKS, matched_report.PROVIDERS, (1, 2, 3))))
        expanded = read_json(matched_report.EXTENDED / "sessions.json")
        self.assertEqual(expanded[:len(rows)], rows)
        self.assertEqual([(r["arm"], r["provider"], r["turn"]) for r in expanded],
                         list(product(matched_report.SIX_STACKS, matched_report.PROVIDERS, (1, 2, 3))))
        experiment = read_json(driver.FACTORIAL / "sessions.json")
        self.assertEqual([(r["configuration"], r["provider"], r["turn"]) for r in experiment],
                         list(product(driver.CONFIGURATIONS, matched_report.PROVIDERS, (1, 2, 3))))
        trusted = read_json(driver.TRUSTED / "sessions.json")[6:]
        self.assertEqual([(r["provider"], r["turn"]) for r in trusted],
                         list(product(matched_report.PROVIDERS, (1, 2, 3))))
        efficiency = read_json(driver.EFFICIENCY / "sessions.json")
        self.assertEqual([(r["configuration"], r["provider"], r["turn"]) for r in efficiency],
                         list(product(driver.EFFICIENCY_ARMS, matched_report.PROVIDERS, (1, 2, 3))))
        archives = ((driver.DURABLE, expanded), (driver.FACTORIAL, experiment),
                    (driver.TRUSTED, trusted), (driver.EFFICIENCY, efficiency))
        for base, row in ((root, item) for root, items in archives for item in items):
            with self.subTest(archive=base, session=row["session"]):
                folder = base / row["session"]
                if row["native"] == "passed":
                    path = driver.DURABLE / row["nativePath"] if "nativePath" in row else folder / "native.json"
                    effects = read_json(path)["cases"]
                    self.assertEqual(effects["fulfillment"]["inventoryChanges"], [[5, 2, 1]])
                    changes = effects["compensation"]["inventoryChanges"]
                    self.assertEqual([change[:2] for change in changes], [[5, 2], [2, 5]])
                    self.assertNotEqual(changes[0][2], changes[1][2])
                for case in read_json(folder / "concurrency.json").get("cases", []):
                    if case.get("kind") == "passed":
                        replies = {key: tuple(value) for key, value in case["results"].items()}
                        winners = contention.verify(case["initial"], replies, case["ledger"],
                                                    inherited=row["arm"] in driver.ARMS)
                        self.assertEqual(case["winners"], winners)
                        self.assertEqual(case["ledger"], case["afterReplay"])
        control = read_json(root / "conventional-typescript/claude1.json")
        self.assertEqual(control["cases"]["compensation"]["inventoryChanges"], [])
        self.assertEqual(control["compliance"], "failed")
