"""Regression checks for the warehouse handoff, including separation of author and grader inputs."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import dump, sha
from sdk_release import relock, upgrade
from warehouse_grade import SettlementMode, main, payment_upgrade, verify_reservation
from warehouse_replay import check_control, check_provider_upgrade, check_stores, publication_checks, wire_grade


class StoreTests(unittest.TestCase):
    """Ensure a plausible application grade cannot conceal swapped physical inputs."""

    def test_restore_failure_restores_lock_permissions(self):
        """Run the actual permission change, failing only the container invocation."""
        with TemporaryDirectory() as folder:
            root = Path(folder)
            lock = root / "packages.lock.json"
            lock.touch()
            lock.chmod(0o440)

            def failed_restore(*args, **kwargs):
                """Require a writable export before simulating a failed restore."""
                self.assertEqual(0o666, lock.stat().st_mode & 0o777)
                raise OSError("No container")

            with patch("sdk_release.subprocess.run", side_effect=failed_restore):
                with self.assertRaisesRegex(OSError, "No container"):
                    relock(root, ".")
            self.assertEqual(0o440, lock.stat().st_mode & 0o777)

    def test_settlement_modes_and_incompatible_faults(self):
        """Only explicit upgrades stage a replacement. Other stages cannot change settlement schedules."""
        self.assertEqual([(False, None), (True, None), (True, "capture"), (True, "refund")],
                         [(mode.pending, mode.upgrade_after) for mode in SettlementMode])
        for stage, options in (("payment", ["--settlement-mode", "pending"]),
                               ("settlement", ["--settlement-mode", "upgrade-refund", "--fuzz"]),
                               ("payment", ["--payment-upgrade", "--fuzz"]),
                               ("payment", ["--payment-upgrade", "--carry", "out"]),
                               ("settlement", ["--payment-upgrade"]),
                               ("settlement", ["--commit-fault"]), ("settlement", ["--decline-fault"])):
            with self.subTest(stage=stage, options=options), patch("sys.stderr"), patch(
                    "sys.argv", ["warehouse_grade", stage, "work", "input", "output", *options]):
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(2, error.exception.code)

    def test_payment_upgrade_requires_one_switch(self):
        """A successful grade alone cannot prove that a pending payment survived an upgrade."""
        from argparse import Namespace

        args = Namespace(migration_arg=["--migrate-only"], decline_fault=True)
        for count in range(3):
            def exercise(*unused, replace):
                """Return a plausible success despite a missing or duplicated handoff."""
                for _ in range(count):
                    replace()
                return {"kind": "passed"}

            with self.subTest(count=count), patch("warehouse_grade.install_replacement") as install:
                if count == 1:
                    result = payment_upgrade(exercise, args, "host", None, None, "order")
                    self.assertEqual({"kind": "passed", "replacementAfter": "decline"}, result)
                    install.assert_called_once_with("host", args.migration_arg)
                else:
                    with self.assertRaises(RuntimeError):
                        payment_upgrade(exercise, args, "host", None, None, "order")

    def test_submitted_test_upgrade_is_opt_in(self):
        """Default upgrades preserve test pins. An integrated replay relocks both projects in order."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "dependency-manifest.json"
            dump(manifest, dict(sourceRevision="12345678deadbeef", packages=[]))
            app = root / "src/Fulfillment.Application/Fulfillment.Application.csproj"
            tests = root / "tests/Fulfillment.Tests/Fulfillment.Tests.csproj"
            for project in (app, tests):
                project.parent.mkdir(parents=True)
            for include in (False, True):
                with self.subTest(include=include), patch("sdk_release.relock") as restore:
                    app.write_text("feedface")
                    tests.write_text("feedface")
                    upgrade(root, root, "feedface", sha(manifest), include_tests=include)
                    self.assertEqual("12345678", app.read_text())
                    self.assertEqual("12345678" if include else "feedface", tests.read_text())
                    expected = ["src/Fulfillment.Application"]
                    if include:
                        expected.append("tests/Fulfillment.Tests")
                    self.assertEqual(expected, [call.args[1] for call in restore.call_args_list])

    def test_provider_repeat_changes_only_the_mcp_binary_and_tree(self):
        """A new server cannot silently give the author another task, tool or container."""
        original = dict(dispatchSha256={"cohesive-mcp": "fixed"}, tools=["learn"], containerOptions=["--read-only"],
                        serverDll="old", serverTreeSha256="old-tree")
        updated = dict(original, serverDll="new", serverTreeSha256="new-tree")
        check_provider_upgrade(original, updated)
        for key in ("dispatchSha256", "tools", "containerOptions", "serverDll", "unexpected"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                altered = dict(updated)
                if key == "serverDll":
                    del altered[key]
                else:
                    altered[key] = "different"
                check_provider_upgrade(original, altered)

    def test_restored_pair_requires_both_hashes(self):
        """Changing either database invalidates a two-store checkpoint before it reaches a new author."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pg = root / "database.dump"
            es = root / "search.tar.gz"
            pg.write_bytes(b"committed postgres")
            es.write_bytes(b"active search")
            seed = dict(databaseSha256=sha(pg), searchSha256=sha(es))
            dump(root / "checkpoint.json", seed)
            self.assertEqual(check_stores(root, True), seed)
            for store in (pg, es):
                with self.subTest(store=store.name):
                    contents = store.read_bytes()
                    store.write_bytes(b"author scratch data")
                    with self.assertRaises(ValueError):
                        check_stores(root, True)
                    store.write_bytes(contents)

    def test_payment_requires_original_reservation(self):
        """A valid digest alone cannot admit an unrelated order, changed receipt or duplicated effect."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "provider-ledger.json"
            row = ["key", "order", "partner-widget", 2, "receipt"]
            grade = dict(orderId="order", reference="receipt")
            dump(path, [row])
            seed = dict(reservedOrderId="order", providerSha256=sha(path))
            verify_reservation(root, seed, grade)
            with self.assertRaises(ValueError):
                verify_reservation(root, dict(seed, reservedOrderId="other"), grade)
            for rows in ([], [row, row], [[*row[:-1], "wrong"]], [["", *row[1:]]]):
                with self.subTest(rows=rows):
                    dump(path, rows)
                    with self.assertRaises(ValueError):
                        verify_reservation(root, seed, grade)
                    with self.assertRaises(ValueError):
                        verify_reservation(root, dict(seed, providerSha256=sha(path)), grade)

    def test_wire_requires_both_payment_decisions(self):
        """Preserve failed workloads and reject a superficially complete run without a decline."""
        self.assertEqual("setup", wire_grade("payment", dict(kind="setup")))
        self.assertEqual("behavioral", wire_grade("payment", dict(kind="behavioral")))
        result = dict(seed=114, commands=64, restartGroups=4, authorized=6, declined=0)
        with self.assertRaises(ValueError):
            wire_grade("payment", result)
        self.assertEqual("passed", wire_grade("payment", dict(result, authorized=5, declined=1)))

    def test_version_only_failure_preserves_the_distinct_task_grade(self):
        """A version-only handoff failure needs separate task evidence and identical page contents."""
        with TemporaryDirectory() as directory:
            run = Path(directory)
            stores = run / "restore-control"
            stores.mkdir()
            for name in ("database.dump", "search.tar.gz"):
                (stores / name).write_bytes(name.encode())
            dump(run / "restart.json", dict(databaseSha256=sha(stores / "database.dump"),
                 searchSha256=sha(stores / "search.tar.gz"), before={"H": 1}, after={"H": 2}, exactPages=True))
            grade = dict(kind="behavioral", assertion="restore-documents-and-versions",
                         expected={"H": dict(version=1, source=["first"])},
                         observed={"H": dict(version=2, source=["first"])})
            with self.assertRaises(FileNotFoundError):
                publication_checks(run, "cohesive-mcp", True, grade)
            dump(run / "task-only.json", dict(kind="passed"))
            self.assertEqual(publication_checks(run, "cohesive-mcp", True, grade), ("passed", "behavioral"))
            grade["observed"]["H"]["source"] = []
            with self.assertRaises(ValueError):
                publication_checks(run, "cohesive-mcp", True, grade)

    def test_setup_error_is_not_a_negative_control(self):
        """An unreachable app cannot establish that a control detected a missing requirement."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            dump(root / "control.json", dict(kind="setup", detail="unavailable"))
            with self.assertRaises(ValueError):
                check_control("historical", root)
            dump(root / "control.json", dict(kind="behavioral", assertion="invalid-rate", expected=400, observed=404))
            check_control("historical", root)

    def test_before_cutover_needs_only_postgres(self):
        """An empty cluster is created for the publication request and never borrowed from a later task."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pg = root / "database.dump"
            pg.write_bytes(b"import complete")
            seed = dict(databaseSha256=sha(pg))
            dump(root / "checkpoint.json", seed)
            self.assertEqual(check_stores(root, False), seed)
            with self.assertRaises(KeyError):
                check_stores(root, True)


class FreezeTests(unittest.TestCase):
    """Keep generated bytecode out of text patches without excluding new Python test sources."""

    def test_imported_test_leaves_a_cache(self):
        """A generated binary file must not prevent a complete freeze at budget cutoff."""
        from freeze_session import freeze

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            session = root / "session"
            tests = session / "work/tests"
            cache = tests / "__pycache__"
            source.mkdir()
            cache.mkdir(parents=True)
            (cache / "test.cpython-312.pyc").write_bytes(b"\xff")
            (tests / "test.py").write_text("assert True\n")
            dump(session / "dispatch.json", dict(source={}))
            for name in ("session.json", "checkpoint.json", "grade.json", "database.dump", "events.jsonl"):
                (session / name).touch()
            freeze(source, session, root / "frozen")
            patch = (root / "frozen/submission.patch").read_text()
            self.assertIn("tests/test.py", patch)
            self.assertNotIn("__pycache__", patch)
