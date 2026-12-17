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

    @skipUnless((DATA / "controls.json").exists(), "control evidence pending")
    def test_replay_and_isolation(self):
        """Require byte-identical assignment sources and keep diagnostic repeats outside grades."""
        from test_repeat import submission_digest

        controls = read_json(DATA / "controls.json")
        for slot, control in controls.items():
            self.assertEqual(control["publicPatch"], sha(PRIOR / "submissions" / (slot + ".patch")))
            self.assertEqual(control["original"]["source"], control["upgraded"]["source"])
            self.assertEqual(control["original"]["errors"], ["CS0029", "CS1662"])
            self.assertEqual(control["upgraded"]["exit"], 0)
            self.assertEqual(control["upgraded"]["checks"], read_json(DATA / "smoke.json")["clean"])
            self.assertEqual(len(control["checks"]), 27)
            self.assertEqual(control["secondWarehouse"]["kind"], "passed")

        trees = {}
        failures = {}
        for row in read_json(DATA / "results.json"):
            slot = row["slot"]
            self.assertEqual(row["patch"], submission_digest(DATA, slot))
            trees[slot] = row["tree"]
            checks = row["checks"] | {"secondWarehouse": row["secondWarehouse"]}
            for name, check in checks.items():
                if check["kind"] != "passed":
                    failures[slot, name] = check["kind"]
        for slot, control in controls.items():
            trees["prior-" + slot] = control["upgraded"]["tree"]
            for name, kind in control["checks"].items():
                if kind != "passed":
                    failures["prior-" + slot, name] = kind
        for slot, diagnostic in read_json(DATA / "isolated.json").items():
            self.assertEqual(diagnostic["tree"], trees[slot])
            for name, attempt in diagnostic["schedules"].items():
                self.assertEqual(attempt["first"]["kind"], failures.pop((slot, name)))
                self.assertEqual(attempt["isolated"]["kind"], "passed")
        self.assertFalse(failures)
        for slot, result in read_json(DATA / "postrun.json").items():
            self.assertEqual(result["tree"], trees[slot])
