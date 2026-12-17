"""Protect the warehouse authoring isolation, evidence boundaries and change counts."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from cohesive_evals.evidence import sha
from registration_results import archive, changes, signals
from registration_trial import sandbox
from test_repeat import submission_digest


class RegistrationTrialTests(TestCase):
    """Check the new trial without requesting fresh model calls or live databases."""

    def test_validation_isolation(self):
        """Refuse to begin a turn with existing tables, extra grants or an unknown privilege result."""
        with patch("registration_trial.empty_database", return_value=nullcontext("scratch")) as database:
            for result in ("t", "", "f"):
                with patch("registration_trial.query", side_effect=["", result]):
                    if result == "f":
                        with sandbox("host") as fixture:
                            self.assertEqual(fixture, "scratch")
                    else:
                        with self.assertRaises(RuntimeError), sandbox("host"):
                            self.fail("Unsafe fixture admitted")
            database.assert_called_with("host", isolated_admin=True)

    def test_reports(self):
        """Reject trace drift and count only complete author-visible reports, preserving order."""
        outputs = ['cohesive.check/v1 [{"name":"truncated"', None,
                   'cohesive.check/v1 [{"name":"registration","code":"error"}]',
                   '{"build":{},"checks":[{"name":"delivery-schema","status":"passed","code":null}]}']

        def observe(folder, observe_command):
            """Feed a synthetic trace through the same command callback as the real parser."""
            for output in outputs:
                observe_command({"aggregatedOutput": output})
            return {"trace": "pinned"}

        with patch("registration_results.metrics", side_effect=observe):
            with self.assertRaises(ValueError):
                signals(None, {"trace": "changed"})
            self.assertEqual(signals(None, {"trace": "pinned"}), [
                dict(command=3, source="application", checks={"registration": "error"}),
                dict(command=4, source="cli", checks={"delivery-schema": "passed"}),
            ])

    def test_change_regions(self):
        """Count separate replacements, new and deleted files without counting the generated snapshot."""
        with TemporaryDirectory() as directory:
            before = Path(directory)
            after = before / "work"
            after.mkdir()
            (before / "A.cs").write_text("a\nb\nc\n")
            (after / "A.cs").write_text("A\nb\nC\n")
            (after / "B.cs").write_text("new\n")
            (before / "C.cs").write_text("old\n")
            counts = changes(before, after, ["A.cs", "B.cs", "C.cs", "artifacts/development.json"])
            self.assertEqual(counts, {
                "A.cs": dict(kind="modified", regions=2, added=2, removed=2),
                "B.cs": dict(kind="added", regions=1, added=1, removed=0),
                "C.cs": dict(kind="removed", regions=1, added=0, removed=1),
            })

    def test_public_copy(self):
        """Consecutive blank context lines and compressed export must round-trip to the original."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "frozen/1-cli/submission.patch"
            original.parent.mkdir(parents=True)
            original.write_bytes(b"--- a/artifacts/development.json\n+++ b/artifacts/development.json\n"
                                 b"@@ -1 +1 @@\n-old\n+new\n--- a/A.cs\n+++ b/A.cs\n@@ -1,3 +1,3 @@\n \n \n-a\n+b\n")
            destination = root / "submissions"
            destination.mkdir()
            archive(root, "1-cli", destination)
            self.assertNotIn(b"\n \n", (destination / "1-cli.patch").read_bytes())
            self.assertEqual(submission_digest(root, "1-cli"), sha(original))
