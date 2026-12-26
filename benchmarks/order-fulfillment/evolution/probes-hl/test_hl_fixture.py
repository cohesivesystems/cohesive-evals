"""Isolated admission and grading tests for issue 8 without starting a database."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

import qualify as hl


class HoldReviewAdmissionTests(unittest.TestCase):
    """Check saved source, public surface parity, isolation and fault anchors."""

    def setUp(self):
        """Build only disposable parents, never writing to packaged conditions."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fresh = hl.harness.CASE / "conditions"

    def test_exact_independent_parents_and_public_parity(self):
        """All eight patches must reapply without changing the parent or leaking the sibling."""
        aged = hl.BUILD.materialize(self.root / "G3")
        cases = 0
        for profile in hl.PROFILES:
            parent = aged if profile.startswith("G3") else self.fresh
            documents = hl.BUILD.contracts.documents(profile[:2], profile[-1])
            examples = "hold_examples.py" if profile[-1] == "H" else "review_examples.py"
            sibling = "review_examples.py" if profile[-1] == "H" else "hold_examples.py"
            for condition in hl.harness.CONDITIONS:
                folder = self.root / profile / condition
                digest = hl.BUILD.build_tools.reference_fingerprint(parent / condition)
                result = hl.prepare(parent, folder, profile, condition, hl.HERE / "reference")
                self.assertEqual(digest, result["parent"])
                self.assertEqual(digest, hl.BUILD.build_tools.reference_fingerprint(parent / condition))
                self.assertFalse((folder / "tests" / sibling).exists())
                self.assertFalse(any(folder.rglob("*.patch")))
                self.assertFalse(any(folder.rglob("observations.jsonl")))
                for name, content in documents.items():
                    actual = (folder / name).read_text()
                    if name == "CONTRACT.md":
                        self.assertTrue(actual.startswith(content))
                    else:
                        self.assertEqual(actual, content)
                for _, file, before, after, *_ in [*hl.mutations(profile, condition), *hl.regressions(profile, condition)]:
                    self.assertEqual((folder / hl.APP / file).read_text().count(before), 1)
                    self.assertNotEqual(before, after)
                    cases += 1
                if profile.endswith("H"):
                    file, before, after = hl.early_rejection(profile, condition)
                    self.assertEqual((folder / hl.APP / file).read_text().count(before), 1)
                    self.assertNotEqual(before, after)
            tests = {key for key in hl.inventory(self.root / profile / "conventional")
                     if key.startswith("tests/")}
            self.assertEqual(tests, {key for key in hl.inventory(self.root / profile / "cohesive")
                                     if key.startswith("tests/")})
            self.assertIn("tests/" + examples, tests)
            for key in [*documents, *tests,
                        "src/Fulfillment.Application/Program.cs", "src/Fulfillment.Application/Contracts.cs"]:
                self.assertEqual(*(hl.digest(self.root / profile / c / key) for c in hl.harness.CONDITIONS))
        self.assertEqual(cases, 76)

    def test_wrong_age_and_protected_files_rejected(self):
        """Fail on parent drift and non-application deltas before compilation."""
        with self.assertRaisesRegex(ValueError, "Parent snapshot drift"):
            hl.prepare(self.fresh, self.root / "wrong", "G3H", "conventional", hl.HERE / "reference")
        hl.dump(self.root / "G0L-conventional.json", {"../tests/contract_tests.py": {}})
        with self.assertRaisesRegex(ValueError, "source patch"):
            hl.prepare(self.fresh, self.root / "unsafe", "G0L", "conventional", self.root)

    def test_package_and_artifact_drift(self):
        """Reject missing local package bytes and dirty build inputs."""
        source = self.root / "parent" / "cohesive"
        shutil.copytree(self.fresh / "cohesive", source)
        next((source / "packages").glob("*.nupkg")).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "package drift"):
            hl.prepare(source.parent, self.root / "drift", "G0H", "cohesive", hl.HERE / "reference")
        (source / "obj").mkdir()
        with self.assertRaisesRegex(ValueError, "Non-isolated"):
            hl.prepare(source.parent, self.root / "dirty", "G0H", "cohesive", hl.HERE / "reference")

    def test_boolean_strictness(self):
        """Even a numeric zero is not an unmarked Boolean."""
        probe = hl.Probe(None, False, True, None, self.root)
        with self.assertRaises(hl.Failure):
            probe.check("L-01", "shape", {"marked": 0}, {"marked": False})

    def test_preview_contains_only_the_matching_prompt_and_clean_parent(self):
        """Verify all eight input inventories without exposing or applying any reference delta."""
        output = self.root / "preview"
        with patch.object(hl, "apply_delta", wraps=hl.apply_delta) as applied:
            records = hl.preview(output, hl.PROFILES, hl.harness.CONDITIONS)
        self.assertEqual([call.args[1] for call in applied.call_args_list], [hl.HERE / "visible.patch"] * 8)
        self.assertEqual(len(records), 8)
        self.assertEqual(records, json.loads((output / "inputs.json").read_text())["packets"])
        for profile in hl.PROFILES:
            for condition in hl.harness.CONDITIONS:
                name = profile + "-" + condition
                current = records[name]
                sibling = profile[:2] + ("L" if profile.endswith("H") else "H") + "-" + condition
                self.assertEqual(current["parent"], records[sibling]["parent"])
                self.assertEqual(current["files"], hl.inventory(output / name))
                self.assertEqual(current["digest"], hl.fingerprint(current["files"]))
                example = "hold_examples.py" if profile.endswith("H") else "review_examples.py"
                self.assertEqual([f for f in current["files"] if f.endswith("_examples.py")],
                                 ["work/tests/" + example])
                self.assertEqual(current["files"]["prompt.md"],
                                 records["G0" + profile[-1] + "-conventional"]["files"]["prompt.md"])
                self.assertFalse(any(f.endswith((".patch", ".log")) for f in current["files"]))
        with self.assertRaises(FileExistsError):
            hl.preview(output, hl.PROFILES, hl.harness.CONDITIONS)

    def test_no_inherited_private_files_or_links(self):
        """A link must be rejected before copying, even if its destination is ordinary text."""
        source = self.root / "parent" / "conventional"
        shutil.copytree(self.fresh / "conventional", source)
        hidden = self.root / "not-an-input"
        hidden.write_text("private")
        for name in ("tests/review_examples.py", "score.json", "change.patch", "raw.log"):
            with self.subTest(name=name):
                path = source / name
                path.write_text("private")
                with self.assertRaisesRegex(ValueError, "Non-isolated"):
                    hl.stage_parent(source.parent, self.root / "public", "G0H", "conventional")
                path.unlink()
        readme = source / "README.md"
        readme.unlink()
        readme.symlink_to(hidden)
        with self.assertRaisesRegex(ValueError, "link"):
            hl.stage_parent(source.parent, self.root / "public", "G0H", "conventional")
        self.assertFalse((self.root / "public").exists())

    def test_aged_visible_stock_checks_require_defaults_and_preserve_configured_values(self):
        """Model older and current public responses using only the staged G3 client."""
        parent = hl.BUILD.materialize(self.root / "G3")
        public = self.root / "staged"
        hl.stage_parent(parent, public, "G3H", "conventional")
        client = hl.harness.load("hl_staged_client", public / "tests/contract_tests.py").Client("unused")
        base = dict(sku="s", available=4)
        for actual, expected in (
            (dict(base, maxPerOrder=2147483647, quarantined=False), base),
            (dict(base, maxPerOrder=2, quarantined=False), dict(base, maxPerOrder=2)),
            (dict(base, maxPerOrder=2, quarantined=True), dict(base, maxPerOrder=2, quarantined=True)),
        ):
            with patch.object(client, "request", return_value=(200, actual)):
                client.expect("stock", "GET", "/inventory/s", 200, expected=expected)
        for wrong in (base, dict(base, maxPerOrder=2147483647, quarantined=0),
                      dict(base, maxPerOrder=2147483647, quarantined=True),
                      dict(base, maxPerOrder=10, quarantined=False)):
            with patch.object(client, "request", return_value=(200, wrong)), self.assertRaises(AssertionError):
                client.expect("wrong stock", "GET", "/inventory/s", 200, expected=base)

    def test_no_changed_prompt_reaches_the_output(self):
        """A content change in an otherwise allowed public file invalidates the gold packet."""
        destination = self.root / "drifted"
        with patch.object(hl, "prompt", return_value="Changed"), self.assertRaisesRegex(
                ValueError, "Changed gold inputs"):
            hl.preview(destination, ["G0H"], ["conventional"])
        self.assertEqual(list(destination.iterdir()), [])

    def test_summary_files_do_not_substitute_for_the_package_manifest(self):
        """Reject extra package material and missing public inputs before staging."""
        source = self.root / "parent" / "cohesive"
        shutil.copytree(self.fresh / "cohesive", source)
        notes = source / "packages/private.txt"
        notes.write_text("not a package")
        with self.assertRaisesRegex(ValueError, "package drift"):
            hl.stage_parent(source.parent, self.root / "public", "G0L", "cohesive")
        notes.unlink()
        manifest = source / "dependency-manifest.json"
        original = manifest.read_bytes()
        extras = json.loads(original)
        extra = source / "packages/Cohesive.Unused.1.0.0.nupkg"
        extra.write_bytes(b"extra")
        extras["packages"].append(dict(file=extra.name, sha256=hl.digest(extra)))
        hl.dump(manifest, extras)
        with self.assertRaisesRegex(ValueError, "locked Cohesive"):
            hl.stage_parent(source.parent, self.root / "public", "G0L", "cohesive")
        manifest.write_bytes(original)
        extra.unlink()
        (source / "tests/contract_tests.py").unlink()
        with self.assertRaisesRegex(ValueError, "Parent snapshot drift"):
            hl.stage_parent(source.parent, self.root / "public", "G0L", "cohesive")
        self.assertFalse((self.root / "public").exists())

    def test_fail_closed_credit(self):
        """An incidental error or another behavioral failure cannot qualify the planted fault."""
        fault = next(hl.mutations("G0H", "conventional"))
        cases = [(TimeoutError(), "unqualified", False),
                 (hl.Failure("H-05", "other", 1, 2), "behavioral", False),
                 (hl.Failure("H-01", fault[-1], 1, 2), "behavioral", False),
                 (hl.Failure("H-05", fault[-1], 1, 2), "behavioral", True)]
        for index, (error, kind, passed) in enumerate(cases):
            folder = self.root / str(index)
            with contextlib.redirect_stdout(io.StringIO()), patch.object(hl, "capture"), \
                    patch.object(hl.BUILD.build_tools, "build_candidate"), \
                    patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                    patch.object(hl, "exercise", side_effect=error):
                result = hl.candidate(Mock(container="test"), self.fresh, "G0H", "conventional", hl.HERE / "reference", folder, fault)
            self.assertEqual((result["kind"], result["passed"]), (kind, passed))
            self.assertEqual(result, json.loads((folder / "score.json").read_text()))
            self.assertNotIn("passed", result["obligations"].values())

    def test_build_failure_never_becomes_behavioral(self):
        """Keep all seven obligations unevaluated when the participant cannot build."""
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(hl.BUILD.build_tools, "build_candidate", side_effect=RuntimeError("compile")), \
                patch.object(hl, "exercise") as exercise:
            result = hl.candidate(None, self.fresh, "G0L", "conventional", hl.HERE / "reference", self.root / "bad")
        exercise.assert_not_called()
        self.assertEqual((result["kind"], result["stage"], result["passed"]), ("unqualified", "build", False))
        self.assertEqual(set(result["obligations"].values()), {"not-evaluated"})

    def test_secondary_cleanup_diagnostic_is_retained(self):
        """Save the actual mismatch and the failed teardown together in the candidate score."""
        fault = next(case for case in hl.mutations("G0L", "conventional") if case[0] == "lost-pending")
        mismatch = hl.Failure("L-06", "pending duplicate", 409, 202)
        mismatch.add_note("Pending barrier cleanup failed")
        folder = self.root / fault[0]
        with contextlib.redirect_stdout(io.StringIO()), patch.object(hl, "drop_database"), \
                patch.object(hl.BUILD.build_tools, "build_candidate"), \
                patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                patch.object(hl, "exercise", side_effect=mismatch):
            hl.candidate(None, self.fresh, "G0L", "conventional", hl.HERE / "reference", folder, fault)
        record = json.loads((folder / "score.json").read_text())
        self.assertEqual((record["kind"], record["obligation"], record["assertion"]),
                         ("behavioral", "L-06", "pending duplicate"))
        self.assertEqual(record["diagnostics"], mismatch.__notes__)
