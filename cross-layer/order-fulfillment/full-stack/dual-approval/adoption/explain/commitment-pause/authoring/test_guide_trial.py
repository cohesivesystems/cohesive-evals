"""Protect the docs-only comparison without a model or database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cohesive_evals.evidence import dump, read_json, sha
from guide_trial import DATA, EXPORT, GUIDE, PRIOR, check_delta


class GuideTrialTests(TestCase):
    """Verify that a docs edit cannot quietly change the application or task."""

    def test_only_guide_and_its_fingerprint(self):
        """Accept the guide alone and reject stale or altered documents and extra source."""
        with TemporaryDirectory() as scratch:
            before, after = (Path(scratch) / name for name in ("old", "new"))
            for folder in (before, after):
                (folder / EXPORT).parent.mkdir(parents=True)
                (folder / GUIDE).write_text("original")
                dump(folder / EXPORT, dict(inputs={GUIDE: sha(folder / GUIDE)}, documents=["same"]))
            (after / GUIDE).write_bytes((DATA / GUIDE).read_bytes())
            with self.assertRaises(ValueError):
                check_delta(before, after)
            export = read_json(after / EXPORT)
            export["inputs"][GUIDE] = sha(after / GUIDE)
            dump(after / EXPORT, export)
            check_delta(before, after)
            dump(after / EXPORT, export | dict(documents=["changed"]))
            with self.assertRaises(ValueError):
                check_delta(before, after)
            dump(after / EXPORT, export)
            (after / "new.cs").write_text("class New {}")
            with self.assertRaises(ValueError):
                check_delta(before, after)

    def test_pinned_inputs(self):
        """Keep scenario, technology, budget and assignment identical across campaigns."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for key in ("prompt", "model", "controller", "binary", "order", "image", "postgres", "sdk",
                    "digest", "budget", "seconds", "checkpoint"):
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(new["previousStarter"], old["starter"])
        self.assertNotEqual(new["starter"], old["starter"])
        for path, expected in new["hashes"].items():
            self.assertEqual(sha(DATA.parent / path), expected)
