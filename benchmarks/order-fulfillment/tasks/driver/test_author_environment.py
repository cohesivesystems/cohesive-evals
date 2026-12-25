"""Check shared author inputs and dispatch controls without a live model or Docker."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from author_environment import smoke
from author_session import author
from environment_report import ROOT, STARTER, expected_dispatch, report


class EnvironmentTests(unittest.TestCase):
    """Do not allow setup variants to change the task, candidate source or test requirements."""

    def setUp(self):
        """Read the six individually checked starter manifests."""
        self.environment = json.loads((ROOT / "environment.json").read_bytes())

    def test_only_starter_and_image_change(self):
        """Public requests, dependencies and databases match per arm and stage."""
        for stage, arms in self.environment["stages"].items():
            for arm in arms:
                before = expected_dispatch(stage, arm, None)
                after = expected_dispatch(stage, arm, self.environment)
                self.assertEqual(self.environment["image"], after.pop("authorImage"))
                added = after["source"].keys() - before["source"].keys()
                self.assertEqual(len(added), 4)
                for path in added:
                    self.assertTrue(path.startswith(STARTER))
                    after["source"].pop(path)
                self.assertEqual(before, after)

    def test_template_drift(self):
        """Reject an unexpected file, a changed placeholder or a green empty suite."""
        for section, key, value in (("tests", "solution.cs", "unexpected"),
                                    ("tests", "Program.cs", "modified"),
                                    ("checks", "placeholderExit", 0)):
            pin = deepcopy(self.environment)
            pin["stages"]["remainder"]["conventional"][section][key] = value
            with self.assertRaises(ValueError):
                expected_dispatch("remainder", "conventional", pin)

    def test_refuse_mismatched_author_images(self):
        """A missing, mutable or substituted image must fail before creating a participant copy."""
        digest = self.environment["image"]
        for declared, requested in ((digest, None), (None, digest), (digest, "sha256:" + "0"*64),
                                    ("latest", "latest")):
            with TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "conventional/work").mkdir(parents=True)
                checkpoint = root / "evidence/conventional/checkpoint.json"
                checkpoint.parent.mkdir(parents=True)
                checkpoint.write_text(json.dumps(dict(source={}, authorImage=declared, databaseSha256="x")))
                with self.assertRaisesRegex(ValueError, "Author image"):
                    asyncio.run(author("conventional", root, None, root / "run", None, None,
                                       stage=root, author_image=requested))
                self.assertFalse((root / "run").exists())

    def test_empty_success_is_an_admission_failure(self):
        """A successful untouched project would hide a missing suite."""
        with patch("author_environment.compiled_host") as host, patch("author_environment.command") as run:
            host.return_value.__enter__.return_value = ("host", run.return_value)
            run.return_value.returncode = 0
            with self.assertRaisesRegex(RuntimeError, "unimplemented"):
                smoke(None, self.environment["image"], None, None)

    def test_paired_archive(self):
        """Reproduce all evidence digests, first budget stops and both fresh grades per task and arm."""
        result = report()
        self.assertEqual(result, json.loads((ROOT / "report.json").read_bytes()))
        keys = {(r["task"], r["arm"], r["cohort"]) for r in result["sessions"]}
        self.assertEqual(len(keys), 12)
