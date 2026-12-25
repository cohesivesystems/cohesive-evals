"""Test grader boundaries and the fixed author assignment without credentials or live services."""
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from controls import DEFECTS, caught, plant
from trial import ORDER, assignment, ticket
from verify_pause import Pause, SCENARIOS, panel
from verify_membership import WrongObservation


def sealed_input(folder, name):
    """Resolve the original .NET-only grader separately from the live multi-runtime driver."""
    if name == "../../../../driver/grade_release.py":
        return folder / "grade_release.py.txt"
    return folder / name


class PauseTests(unittest.TestCase):
    """Preserve the assessment inventory and fail closed on false-positive controls."""

    def test_inventory(self):
        """Keep inherited schedules intact and allocate separate fixtures per admission path."""
        checks = panel(None)
        self.assertEqual(14, len(SCENARIOS))
        self.assertEqual(27, len(checks))
        for name, check in SCENARIOS.items():
            self.assertIs(check, checks[name])
        for group in ("drain", "order"):
            for path in ("reserve", "expire", "approve"):
                self.assertIn(f"pause.{group}.{path}", checks)

    def test_named_controls(self):
        """Only the expected business mismatch can qualify a deliberately broken build."""
        self.assertEqual(len(DEFECTS), 6)
        for fault in DEFECTS.values():
            self.assertIn(fault.case, panel(None))
            self.assertTrue(caught(dict(kind="behavioral", assertion=fault.assertion), fault))
            for kind in ("build", "setup", "unsupported", "passed"):
                self.assertFalse(caught(dict(kind=kind, assertion=fault.assertion), fault))
            self.assertFalse(caught(dict(kind="behavioral", assertion="access.transport"), fault))

    def test_mutation_anchors(self):
        """Reject missing and ambiguous mutation anchors before changing a source file."""
        with TemporaryDirectory() as directory:
            for fault in DEFECTS.values():
                name, before, _ = fault.edits[0]
                for count in (0, 2):
                    path = Path(directory) / name
                    path.write_text(before * count)
                    with self.assertRaises(ValueError):
                        plant(Path(directory), fault)
                    self.assertEqual(before * count, path.read_text())

    def test_delivery(self):
        """Allow a retry but reject missing attempts, changed keys, wrong routes or forwarded credentials."""
        case = object.__new__(Pause)
        case.partner = "fixture"
        call = ["/reservations", "one", 0]
        prior = [["/replacements", "older", 0]]
        with patch("verify_pause.attempts") as observed:
            observed.return_value = prior + [call, call]
            case.delivery(prior, "one", "/reservations")
            for bad in ([], [["/replacements", "one", 0]], [[call[0], "two", 0]], [[call[0], "one", 1]]):
                observed.return_value = prior + bad
                with self.assertRaises(WrongObservation):
                    case.delivery(prior, "one", "/reservations")

    def test_balanced_access(self):
        """The four slots receive one neutral ticket and only the middle two have a reader mount."""
        self.assertEqual([False, True, True, False], [bool(assignment(slot)) for slot in ORDER])
        self.assertEqual(4, len(set(ORDER)))
        self.assertIn("60,000", ticket())
        self.assertIn("45 minutes", ticket())
        for word in ("cohesive", "explain --", "mcp"):
            self.assertNotIn(word, ticket().lower())
        with self.assertRaises(ValueError):
            assignment("3-cli")

    def test_only_distinctive_evidence(self):
        """Shared boilerplate and comments cannot establish that an author inspected a file."""
        from trial import source_lines

        shared = "public sealed record SharedDeclaration(string Argument);"
        distinctive = "public sealed record OnlyInOneDeclaration(string Argument);"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src").mkdir()
            (root / "src/One.cs").write_text(f"{shared}\n{distinctive}\n// {distinctive}\n")
            (root / "src/Two.cs").write_text(shared)
            self.assertEqual(source_lines(root), {distinctive: "src/One.cs"})

    def test_published_qualification(self):
        """Verify the original starter, graded controls and exact frozen implementation hashes."""
        from cohesive_evals.evidence import read_json, sha
        from trial import BASE, HERE

        pins = read_json(HERE / "pins.json")
        self.assertEqual(pins["starter"], BASE["cases"]["2"])
        self.assertEqual(pins["order"], list(ORDER))
        for name, digest in pins["hashes"].items():
            self.assertEqual(sha(sealed_input(HERE, name)), digest, name)
        evidence = pins["qualification"]
        checks = evidence["reference"]
        self.assertEqual(set(checks), set(panel(None)))
        self.assertEqual({row["kind"] for row in checks.values()}, {"passed"})
        for kind in ("reserve", "expire", "approve"):
            self.assertTrue(checks["pause.order." + kind]["overlap"])
        self.assertEqual(checks["pause.upgrade"], dict(kind="passed", outage=True, migrations=2,
                                                      commits=1, revision=3))
        controls = evidence["controls"]
        trees = {evidence["tree"]}
        for name, fault in DEFECTS.items():
            self.assertEqual(controls[name]["scenario"], fault.case)
            self.assertEqual(controls[name]["assertion"], fault.assertion)
            self.assertNotEqual(controls[name]["expected"], controls[name]["observed"])
            trees.add(controls[name]["tree"])
        self.assertEqual(len(trees), 7)

    def test_published_sessions(self):
        """Keep every assigned turn, its exact diff and all prerequisite classifications."""
        from hashlib import sha256
        from cohesive_evals.evidence import read_json
        from trial import HERE

        rows = read_json(HERE / "results.json")
        self.assertEqual([row["slot"] for row in rows], list(ORDER))
        self.assertEqual(len({row["trace"] for row in rows}), len(ORDER))
        for row in rows:
            slot = row["slot"]
            self.assertEqual(row["reader"], bool(assignment(slot)))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            patch = (HERE / "submissions" / f"{slot}.patch").read_bytes()
            # Restore the space prefix on blank diff context lines to check the frozen hash.
            original = b"".join(b" \n" if line == b"\n" else line for line in patch.splitlines(True))
            export = HERE / "submissions" / f"{slot}.export.patch.gz"
            if export.exists():
                original = gzip.decompress(export.read_bytes()) + original
            self.assertEqual(sha256(original).hexdigest(), row["patch"])
            checks = row["checks"]
            self.assertEqual(set(panel(None)), set(checks))
            for check in checks.values():
                if check["kind"] == "blocked":
                    self.assertIn(checks[check["prerequisite"]]["kind"], ("build", "setup"))

    def test_diagnostic_is_separate(self):
        """Retain the observed rejection failures even when a small diagnostic patch passes."""
        from cohesive_evals.evidence import read_json, sha
        from trial import HERE

        report = read_json(HERE / "diagnostic.json")
        row = next(r for r in read_json(HERE / "results.json") if r["slot"] == report["slot"])
        self.assertEqual(row["tree"], report["original"])
        self.assertNotEqual(row["tree"], report["diagnostic"])
        self.assertEqual(sha(HERE / "approval-diagnostic.patch"), report["patch"])
        self.assertEqual(set(report["scored"]), {"pause.approve", "pause.order.approve"})
        self.assertEqual(report["scored"].keys(), report["unscored"].keys())
        for name, original in report["scored"].items():
            self.assertEqual(row["checks"][name]["kind"], "behavioral")
            self.assertEqual(row["checks"][name]["assertion"], original["assertion"])
            self.assertEqual(original["expected"], [409, None])
            self.assertEqual(original["observed"][0], 422)
            self.assertEqual(report["unscored"][name]["kind"], "passed")
