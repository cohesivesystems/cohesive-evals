"""Verify the late check policy independently of Docker and author sessions."""
from pathlib import Path
import tempfile
import unittest

from late_build import assets, BASE, CHECK, EXPECTED, read_json, record, sha, verified_assets
from evidence import build_feedback


class VerificationTests(unittest.TestCase):
    """Check visibility accounting and prevent silent changes to the qualified scripts."""

    def test_feedback(self):
        """Ignore ordinary output, command echoes and unrelated actions."""
        commands = [dict(type="commandExecution", aggregatedOutput=line) for line in
                    ["LATE_BUILD passed (compile only)", "text LATE_BUILD passed", "error\nLATE_BUILD failed\n",
                     "LATE_BUILD missing-project", "LATE_BUILD timeout", "PUBLICATION_TEST passed scans=1"]]
        commands.append(dict(type="fileChange"))
        self.assertEqual(build_feedback(commands), dict(lateBuilds=4, latePassed=1, lateFailed=1,
                                                        lateTimeout=1, lateMissing=1))

    def test_pins(self):
        """Both new assets are required and the original shell stays unchanged."""
        baseline = read_json(BASE / "pins.json")["conditions"]["guided"]["tools"]
        pins = assets(baseline)
        self.assertEqual(pins["bash"], baseline["bash"])
        self.assertEqual(pins["rg"], baseline["rg"])
        self.assertNotEqual(pins["publication-test"], baseline["publication-test"])
        self.assertEqual(pins["verify-tests.sh"], sha(CHECK))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            record(root / "verification.json", dict(controls=EXPECTED, tools=pins, staging="stale"))
            with self.assertRaises(ValueError):
                verified_assets(root, baseline)
