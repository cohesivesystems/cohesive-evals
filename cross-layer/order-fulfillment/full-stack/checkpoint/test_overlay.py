"""Check that a nested reference workspace receives every application overlay."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import overlay


class OverlayTests(unittest.TestCase):
    """Exercise Git's different path rules for an output inside a repository."""

    def test_nested_fixture(self):
        """Apply to the nested file, leave the parent untouched and fail on stale input."""
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            folder = repo / "artifacts" / "pair" / "conventional"
            folder.mkdir(parents=True)
            patch = repo / "host.patch"
            patch.write_text("diff --git a/route b/route\n--- a/route\n+++ b/route\n"
                             "@@ -1 +1 @@\n-pack\n+hold\n")
            for base in (repo, folder):
                (base / "route").write_text("pack\n")
            overlay(folder, patch)
            self.assertEqual((folder / "route").read_text(), "hold\n")
            self.assertEqual((repo / "route").read_text(), "pack\n")
            with self.assertRaises(subprocess.CalledProcessError):
                overlay(folder, patch)


if __name__ == "__main__":
    unittest.main()
