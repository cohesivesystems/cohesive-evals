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


class GuideEvidenceTests(TestCase):
    """Reconcile the reviewed event boundaries with the sealed comparison and patches."""

    def test_first_grades(self):
        """Every current outcome has a unique slot, matched trace and reproducible patch."""
        from test_repeat import submission_digest

        rows = read_json(DATA / "results.json")
        old = read_json(PRIOR / "results.json")
        observations = read_json(DATA / "observations.json")
        pairs = read_json(DATA / "comparison.json")
        self.assertEqual([r["slot"] for r in rows], read_json(DATA / "pins.json")["order"])
        for before, after in zip(old, rows, strict=True):
            slot = after["slot"]
            self.assertEqual(before["slot"], slot)
            self.assertEqual(before["checks"].keys(), after["checks"].keys())
            self.assertEqual(after["patch"], submission_digest(DATA, slot))
            self.assertEqual(after["charged"], after["output"] + after["uncached"])
            self.assertEqual(after["stop"], "token-budget")
            for name, row in (("previous", before), ("current", after)):
                notes = observations[slot][name]
                self.assertEqual(notes["trace"], row["trace"])
                self.assertEqual(pairs[slot][name]["trace"], row["trace"])
                self.assertLessEqual(notes["bytesBeforeEditOrStop"], row["shellBytes"])
                self.assertLessEqual(notes["missingBeforeEditOrStop"], row["missingOutputs"])
                edit = notes["firstEdit"]
                self.assertEqual(edit is not None, any(path.startswith("src/") for path in row["changed"]))
                if edit is None:
                    self.assertEqual(notes["bytesBeforeEditOrStop"], row["shellBytes"])
                    continue
                self.assertLess(edit["chargedBefore"], row["charged"])
                self.assertEqual(notes["priorCommands"], edit["ordinal"] - int(edit["event"] == "commandExecution"))
                self.assertLessEqual(notes["fullGuideAt"][0], notes["priorCommands"])

    def test_warehouse_outcomes(self):
        """A startup block yields no credit or behavioral finding on any dependent schedule."""
        for row in read_json(DATA / "results.json"):
            checks = row["checks"]
            extra = row["secondWarehouse"]
            if checks["control.authority"]["kind"] in ("build", "setup"):
                self.assertEqual(sum(check["kind"] == "blocked" for check in checks.values()), 26)
                self.assertEqual(extra, dict(kind="blocked", prerequisite="control.authority"))
            else:
                self.assertNotIn("blocked", [check["kind"] for check in checks.values()])
                self.assertIn(extra["kind"], ("passed", "behavioral"))

    def test_registration_confirmation(self):
        """Require the same application trees for the post-session development checks."""
        records = read_json(DATA / "postrun.json")
        rows = {row["slot"]: row for row in read_json(DATA / "results.json")}
        for slot, record in records.items():
            self.assertEqual(rows[slot]["tree"], record["tree"])
        self.assertEqual(records["1-cli"]["exit"], 0)
        self.assertEqual([check["status"] for check in records["1-cli"]["checks"]], ["passed"] * 3)
        self.assertEqual(records["2-source"]["exit"], 1)
        self.assertEqual(records["2-source"]["checks"][0]["code"], "services.subjectSuccessConflict")
