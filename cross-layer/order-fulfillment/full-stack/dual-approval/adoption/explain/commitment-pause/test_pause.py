"""Test grader boundaries and the fixed author assignment without credentials or live services."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from controls import DEFECTS, caught, plant
from trial import ORDER, assignment, ticket
from verify_pause import Pause, SCENARIOS, panel
from verify_membership import WrongObservation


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
