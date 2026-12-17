"""Check the optional-read trial against its sealed predecessor without spending model tokens."""
from unittest import TestCase

from cohesive_evals.evidence import read_json, sha
from optional_trial import DATA, PRIOR, baseline, inputs, site


class OptionalTrialTests(TestCase):
    """Check the single SDK intervention, controller and prerequisites for the fresh comparison."""

    def test_no_source_overlay(self):
        """The upgrade must not apply any new authoring hints or change the reference patch."""
        original = baseline.DATA
        with inputs():
            self.assertEqual(baseline.ORIGINAL, PRIOR)
            self.assertEqual((baseline.DATA / "starter.patch").read_bytes(), b"")
            self.assertEqual((baseline.DATA / "reference-host.patch").resolve(), original / "reference-host.patch")
        self.assertEqual(baseline.DATA, original)

    def test_matched_assignment(self):
        """Use the same assignment and verify each check and control on the new build."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for key in ("model", "budget", "seconds", "image", "postgres", "controller", "binary",
                    "order", "checkpoint", "prompt"):
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(site.ticket(), new["prompt"])
        self.assertEqual(new["previousStarter"], old["starter"])
        self.assertEqual(new["sdk"]["previous"], old["sdk"]["revision"][:8])
        self.assertNotEqual(new["digest"], old["digest"])
        for name, digest in new["hashes"].items():
            self.assertEqual(sha(DATA.parent / name), digest, name)
        self.assertEqual(set(new["qualification"]["reference"]), set(old["qualification"]["reference"]))
        for grade in new["qualification"]["reference"].values():
            self.assertEqual(grade["kind"], "passed")
        self.assertEqual(set(new["qualification"]["controls"]), set(old["qualification"]["controls"]))
        self.assertEqual(new["secondWarehouse"]["reference"]["kind"], "passed")
        self.assertEqual(new["secondWarehouse"]["guardOnly"]["assertion"], "other.pause")

    def test_controlled_guard_comparison(self):
        """Require the historical error and a complete successful report on the same input patch."""
        probe = read_json(DATA / "guard-check.json")
        self.assertEqual(probe["publicPatch"], sha(PRIOR / "submissions/2-cli.patch"))
        self.assertEqual(probe["original"]["checks"][0]["code"], "expr.result.typeMismatch")
        self.assertEqual(probe["upgraded"]["exit"], 0)
        self.assertEqual(probe["upgraded"]["checks"], read_json(DATA / "smoke.json")["clean"])
