"""Check that the same partial-release sequence drives both runtimes."""
from contextlib import nullcontext
import unittest
from unittest.mock import patch

import grade_release as grader
from preview_release import NODE


class PreviewRuntimeTests(unittest.TestCase):
    """Exercise runtime selection without running a container or a provider."""

    def test_migrations_and_restarts(self):
        """Both passes must migrate and start the selected binary, even with incorrect responses."""
        for runtime in (NODE, grader.DOTNET):
            with self.subTest(runtime=runtime), patch.object(grader, "command") as command, \
                    patch.object(grader, "serve", return_value=nullcontext()) as serve, \
                    patch.object(grader, "http", return_value=(404, None)):
                grade = grader.exercise("host", ["--upgrade"], runtime=runtime)
                self.assertEqual(command.call_count, 2)
                command.assert_called_with("host", *runtime.program, "--upgrade")
                self.assertEqual(serve.call_count, 2)
                serve.assert_called_with("host", runtime=runtime)
                self.assertEqual(grade["kind"], "behavioral")
                self.assertEqual(grade["failures"][0]["assertion"], "open-0")
                self.assertEqual(len(grade["passed"]) + len(grade["failures"]), 33)
