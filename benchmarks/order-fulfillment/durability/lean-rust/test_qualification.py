"""Check build integrity and failure grading without starting Docker or a compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from cohesive_evals.evidence import dump
from cohesive_evals.errors import AdapterError
import prepare
import qualify
from qualify import Scenario


class QualificationTests(TestCase):
    """Guard the boundary between valid negative controls and broken setups."""

    def test_host_inventory_allows_only_seed_edits(self):
        """Catch additions, deletions and edits regardless of the adapter's filename."""
        with TemporaryDirectory() as temp:
            source = Path(temp)
            host = source / "rust/examples/fulfillment"
            host.mkdir(parents=True)
            for name in ("main.rs", "seed.rs", "support.rs"):
                (host / name).write_text(name)
            original = prepare.host_sources(source)
            (host / "seed.rs").write_text("new seed")
            self.assertEqual(prepare.host_sources(source), original)
            (host / "nested").mkdir()
            extra = host / "nested/seed.rs"
            extra.write_text("unapproved adapter")
            self.assertNotEqual(prepare.host_sources(source), original)
            extra.unlink()
            support = host / "support.rs"
            support.write_text("changed")
            self.assertNotEqual(prepare.host_sources(source), original)
            support.unlink()
            self.assertNotEqual(prepare.host_sources(source), original)
            support.symlink_to(host / "seed.rs")
            with self.assertRaisesRegex(ValueError, "Unexpected link"):
                prepare.host_sources(source)

    def test_scenario_keeps_model_and_provider_across_restarts(self):
        """Use the selected deployment on every launch, including a new build directory."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = Mock(output=root, port=1234)
            with Scenario(db, root / "v1", "example", model="alternate.cohesive") as case:
                case.sql = Mock()
                with patch.object(qualify, "run") as seed:
                    case.seed({}, extra_env={"COHESIVE_INVENTORY_PORT": "9876"})
                self.assertEqual(seed.call_args.args[:2], (root / "v1/production", root / "v1/alternate.cohesive"))
                self.assertEqual(seed.call_args.kwargs["env"]["COHESIVE_INVENTORY_PORT"], "9876")
                self.assertNotIn("FULFILLMENT_SETUP", case.env)
                with patch.object(qualify, "host") as host, patch.object(qualify, "wait") as wait:
                    wait.return_value.group.return_value = "http://127.0.0.1:1234"
                    case.launch("before-dispatch")
                    self.assertEqual(host.call_args.args[0], [root / "v1/probe", root / "v1/alternate.cohesive"])
                    case.build = root / "v2"
                    case.restart()
                    command, _, _, env = host.call_args.args
                    self.assertEqual(command, [root / "v2/production", root / "v2/alternate.cohesive"])
                    self.assertEqual(env["COHESIVE_INVENTORY_PORT"], "9876")
                    self.assertNotIn("EVAL_POINT", env)

    def test_manifest_covers_variants_and_overlay(self):
        """Replacements of any host, deployment or build input invalidate the evidence."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(prepare, "HERE", root):
                files = ("production", *prepare.OVERLAYS, *prepare.OVERLAYS.values(),
                         prepare.MODEL, "prepare.py", "build.log")
                for name in files:
                    (root / name).write_text(name)
                dump(root / "build.json", dict(runtime=prepare.PIN, hashes=prepare.hashes(root)))
                prepare.verify(root)
                for name in files:
                    with self.subTest(name=name):
                        (root / name).write_text("replaced")
                        with self.assertRaises(ValueError):
                            prepare.verify(root)
                        (root / name).write_text(name)

    def test_fixture_cannot_reuse_a_build_from_another_pin(self):
        """An SDK override must match even when every executable and overlay hash agrees."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = Mock(PIN="a" * 40)
            with patch.object(prepare, "hashes", return_value={"host": "same"}):
                dump(root / "build.json", dict(runtime=prepare.PIN, hashes={"host": "same"}))
                prepare.verify(root)
                with self.assertRaises(ValueError):
                    prepare.verify(root, fixture)
                dump(root / "build.json", dict(runtime=fixture.PIN, hashes={"host": "same"}))
                prepare.verify(root, fixture)
                with self.assertRaises(ValueError):
                    prepare.verify(root)

    def test_wrong_failure_is_never_a_detection(self):
        """An unrelated assertion or a startup deadline must propagate unchanged."""
        case = Scenario(Mock(output=Path(".")), Path("."), "control")
        errors = [AssertionError("unrelated reservation cardinality"),
                  AdapterError("infrastructure", "barrier deadline")]
        for error in errors:
            with self.subTest(error=error), patch.object(case, "recover", side_effect=error):
                with self.assertRaises(type(error)) as caught:
                    case.reject_mutation("missing-reservation")
                self.assertIs(caught.exception, error)

    def test_exited_host_does_not_qualify(self):
        """An expected timeout from a dead process cannot establish a pending operation."""
        case = Scenario(Mock(output=Path(".")), Path("."), "control")
        case.process = Mock()
        case.process.poll.return_value = 1
        error = AssertionError("Deadline exceeded: recovery completion")
        with patch.object(case, "recover", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "Mutant exited"):
                case.reject_mutation("resume-only-on-post")


if __name__ == "__main__":
    main()
