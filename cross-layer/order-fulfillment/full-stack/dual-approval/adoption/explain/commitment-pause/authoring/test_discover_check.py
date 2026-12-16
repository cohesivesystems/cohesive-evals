"""Check the repeat's treatment boundary and telemetry without author credentials or Docker."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from discover_check import SDK, screen, verify_starter


class CheckDiscoveryTests(TestCase):
    """The starter may change SDK pin but must not teach the author about preflight."""

    def test_no_new_guidance_or_opt_in(self):
        """Refuse even a project flag, a guide line or an added file when checking the starter."""
        with TemporaryDirectory() as tmp:
            prior, starter = Path(tmp) / "old", Path(tmp) / "new"
            for parent, revision in ((prior, "old"), (starter, SDK["revision"][:8])):
                parent.mkdir()
                (parent / "Test.csproj").write_text(f"Sdk.{revision}")
                (parent / "Guide.md").write_text("Original")
            verify_starter(prior, starter, "old")
            for filename in ("Test.csproj", "Guide.md", "Hint.cs"):
                path = starter / filename
                with self.subTest(filename=filename):
                    saved = path.read_bytes() if path.exists() else None
                    path.write_text("CohesiveCheck")
                    with self.assertRaisesRegex(ValueError, filename):
                        verify_starter(prior, starter, "old")
                    if saved is None:
                        path.unlink()
                    else:
                        path.write_bytes(saved)

    def test_screen(self):
        """Separate help exposure, a direct DLL call and missing output. Reject stale traces."""
        def commands(folder, observe_command):
            """Supply the same completed-command fields as the existing transcript reader."""
            for command, output in [
                ("cohesive --help", "check   Build a project and run its declared preflight checks"),
                ("rg RunPreflightAsync", ""),
                ("dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll check --project App.csproj", "check.unsupported"),
                ("ls /opt/cohesive", None),
            ]:
                observe_command(dict(command=command, aggregatedOutput=output))
            return {"trace": "current"}

        with patch("discover_check.metrics", commands):
            self.assertEqual(screen(None, "current"), dict(cli=[3], search=[2], visible=[1, 3], missing=[4]))
            with self.assertRaisesRegex(ValueError, "Trace"):
                screen(None, "other")
