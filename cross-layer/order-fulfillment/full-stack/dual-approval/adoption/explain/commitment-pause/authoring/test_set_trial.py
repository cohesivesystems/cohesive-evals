"""Verify the assignment, comparator and frozen outcomes without launching new sessions."""
from unittest import TestCase, skipUnless

from cohesive_evals.evidence import read_json, sha
from set_trial import DATA, PRIOR, configuration, trial


class SetTrialTests(TestCase):
    """Check the Set intervention against its fixed predecessor."""

    def test_starter_and_task(self):
        """The same prompt, guide, fixture, runner and budget must govern all four slots."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for key in ("model", "budget", "seconds", "image", "postgres", "controller", "binary",
                    "order", "checkpoint", "prompt"):
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(new["prompt"], trial.site.ticket())
        self.assertEqual(new["previousStarter"], old["starter"])
        self.assertEqual(new["sdk"]["previous"], old["sdk"]["revision"][:8])
        self.assertNotEqual(new["digest"], old["digest"])
        self.assertEqual(new["hashes"]["starter-guide/DEVELOPMENT.md"],
                         old["hashes"]["starter-guide/DEVELOPMENT.md"])
        for name, digest in new["hashes"].items():
            self.assertEqual(sha(DATA.parent / name), digest, name)
        with configuration(), trial.inputs():
            self.assertEqual(trial.baseline.ORIGINAL, PRIOR)
            self.assertEqual((trial.baseline.DATA / "starter.patch").read_bytes(), b"")
        self.assertEqual(trial.DATA, PRIOR)

    def test_reference_and_controls(self):
        """Keep the full schedule and require the same independent control failures."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        self.assertEqual(read_json(DATA / "smoke.json"), read_json(PRIOR / "smoke.json"))
        for group in ("reference", "controls"):
            self.assertEqual(new["qualification"][group].keys(), old["qualification"][group].keys())
        for result in new["qualification"]["reference"].values():
            self.assertEqual(result["kind"], "passed")
        self.assertEqual(new["secondWarehouse"]["reference"]["kind"], "passed")
        self.assertEqual(new["secondWarehouse"]["guardOnly"]["assertion"], "other.pause")

    @skipUnless((DATA / "results.json").exists(), "author evidence pending")
    def test_pairing(self):
        """Reconcile trace attribution, charges and retained check IDs by slot."""
        pairs = read_json(DATA / "comparison.json")
        rows = read_json(DATA / "results.json")
        prior = read_json(PRIOR / "results.json")
        notes = read_json(DATA / "observations.json")
        self.assertEqual([row["slot"] for row in rows], list(trial.baseline.ORDER))
        for old, row in zip(prior, rows, strict=True):
            slot = row["slot"]
            self.assertEqual((old["slot"], old["reader"]), (slot, row["reader"]))
            self.assertEqual(old["checks"].keys(), row["checks"].keys())
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            for label, record in (("previous", old), ("current", row)):
                self.assertEqual(notes[slot][label]["trace"], record["trace"])
                self.assertEqual(pairs[slot][label]["trace"], record["trace"])
