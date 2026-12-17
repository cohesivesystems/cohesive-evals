"""Validate the warehouse response comparison without running authors or live fixtures."""
from unittest import TestCase

from cohesive_evals.evidence import read_json, sha
from response_trial import DATA, PRIOR, baseline, inputs, site


class ResponseTrialTests(TestCase):
    """Protect the assignment and the inherited controls against silent changes."""

    def test_overlay(self):
        """The parent already has the guide and startup fixes. Do not apply either again."""
        original = baseline.DATA
        with inputs():
            self.assertEqual((baseline.DATA / "starter.patch").read_bytes(), b"")
            old = read_json(baseline.ORIGINAL / "pins.json")
            self.assertEqual(old["starter"], read_json(PRIOR / "pins.json")["starter"])
            self.assertEqual(old["qualification"], read_json(site.DATA / "pins.json")["qualification"])
        self.assertEqual(baseline.DATA, original)

    def test_fixed_inputs(self):
        """Require identical task, guide hash, controller and checkpoint, with distinct SDK pins."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for key in ("model", "budget", "seconds", "image", "postgres", "controller", "binary",
                    "order", "checkpoint", "prompt"):
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(old["starter"], new["previousStarter"])
        self.assertEqual(old["sdk"]["revision"][:8], new["sdk"]["previous"])
        self.assertNotEqual(old["digest"], new["digest"])
        self.assertEqual(sha(PRIOR / "DEVELOPMENT.md"), old["hashes"]["starter-guide/DEVELOPMENT.md"])
        for name, digest in new["hashes"].items():
            self.assertEqual(sha(DATA.parent / name), digest, name)
