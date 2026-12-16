"""Protect the SDK-only change and public evidence for the fresh warehouse comparison."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fresh_pause import SDK, check_starter


class StarterTests(TestCase):
    """The reader and package upgrade must leave the participant's guidance and code intact."""

    def test_only_dependency_changes(self):
        """Allow the SDK version substitution but reject source, guide and build edits."""
        with TemporaryDirectory() as temp:
            before = Path(temp) / "old"
            after = Path(temp) / "new"
            for tree, revision in ((before, SDK["previous"]), (after, SDK["revision"][:8])):
                tree.mkdir()
                (tree / "App.csproj").write_text("Cohesive." + revision)
                (tree / "App.cs").write_text("class App;")
                (tree / "Guide.md").write_text("original")
            check_starter(before, after)
            for name in ("App.cs", "Guide.md", "Extra.md", "App.csproj"):
                path = after / name
                with self.subTest(name=name):
                    initial = path.read_bytes() if path.exists() else None
                    path.write_text("changed")
                    with self.assertRaisesRegex(ValueError, name):
                        check_starter(before, after)
                    if initial is None:
                        path.unlink()
                    else:
                        path.write_bytes(initial)
