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

    def test_replay(self):
        """Only the SDK changes in the maintainer replay. Preserve the original startup block."""
        from verify_pause import panel

        old = read_json(PRIOR / "results.json")[-1]
        replay = read_json(DATA / "replay.json")
        self.assertEqual(old["checks"]["control.authority"]["kind"], "setup")
        self.assertEqual(replay["original"], old["tree"])
        self.assertEqual(replay["publicPatch"], sha(PRIOR / "submissions/2-source.patch"))
        self.assertEqual(replay["export"]["tree"], replay["updated"])
        self.assertEqual(replay["export"]["exit"], 0)
        self.assertEqual(replay["checks"], dict.fromkeys(panel(None), "passed"))
        self.assertEqual(replay["secondWarehouse"]["kind"], "passed")

    def test_frozen_comparison(self):
        """Link each observation, postrun and public patch to exactly one frozen author turn."""
        from test_repeat import submission_digest

        current = read_json(DATA / "results.json")
        paired = read_json(DATA / "comparison.json")
        notes = read_json(DATA / "observations.json")
        post = read_json(DATA / "postrun.json")
        self.assertEqual([row["slot"] for row in current], list(baseline.ORDER))
        for old, row in zip(read_json(PRIOR / "results.json"), current, strict=True):
            slot = row["slot"]
            self.assertEqual((old["slot"], old["reader"]), (slot, row["reader"]))
            self.assertEqual(submission_digest(DATA, slot), row["patch"])
            self.assertEqual(row["charged"], row["output"] + row["uncached"])
            self.assertEqual(set(old["checks"]), set(row["checks"]))
            for label, run in (("previous", old), ("current", row)):
                self.assertEqual(paired[slot][label]["trace"], run["trace"])
                self.assertEqual(notes[slot][label]["trace"], run["trace"])
                self.assertLess(notes[slot][label]["firstEdit"]["chargedBefore"], run["charged"])
            for observations in post.values():
                if slot in observations:
                    self.assertEqual(row["tree"], observations[slot]["tree"])
