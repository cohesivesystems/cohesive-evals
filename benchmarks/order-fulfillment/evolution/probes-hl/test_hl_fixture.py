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
                    self.assertEqual((folder / name).read_text(), content)
                for _, file, before, after, *_ in [*hl.mutations(profile, condition), *hl.regressions(profile, condition)]:
                    self.assertEqual((folder / hl.APP / file).read_text().count(before), 1)
                    self.assertNotEqual(before, after)
                    cases += 1
                if profile.endswith("H"):
                    file, before, after = hl.early_rejection(profile, condition)
                    self.assertEqual((folder / hl.APP / file).read_text().count(before), 1)
                    self.assertNotEqual(before, after)
            for key in [*documents, "tests/" + examples, "tests/contract_tests.py",
                        "src/Fulfillment.Application/Program.cs", "src/Fulfillment.Application/Contracts.cs"]:
                self.assertEqual(*(hl.digest(self.root / profile / c / key) for c in hl.harness.CONDITIONS))
        self.assertEqual(cases, 72)

    def test_wrong_age_and_protected_files_rejected(self):
        """Fail on parent drift and non-application deltas before compilation."""
        with self.assertRaisesRegex(ValueError, "Parent snapshot drift"):
            hl.prepare(self.fresh, self.root / "wrong", "G3H", "conventional", hl.HERE / "reference")
        hl.write(self.root / "G0L-conventional.json", {"../tests/contract_tests.py": {}})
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
