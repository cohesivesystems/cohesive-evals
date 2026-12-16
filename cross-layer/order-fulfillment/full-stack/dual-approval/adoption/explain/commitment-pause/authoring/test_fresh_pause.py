"""Protect the SDK-only change and public evidence for the fresh warehouse comparison."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fresh_pause import SDK, check_starter


class StarterTests(TestCase):
    """The reader and package upgrade must leave the participant's guidance and code intact."""

    def test_only_dependency_changes(self):
        """Allow the SDK version substitution but reject source, guide and build edits."""
        with TemporaryDirectory() as temp:
            before = Path(temp) / "old"
            after = Path(temp) / "new"
            for tree, revision in ((before, SDK["previous"]), (after, SDK["revision"][:8])):
                tree.mkdir()
                (tree / "App.csproj").write_text("Cohesive." + revision)
                (tree / "App.cs").write_text("class App;")
                (tree / "Guide.md").write_text("original")
            check_starter(before, after)
            for name in ("App.cs", "Guide.md", "Extra.md", "App.csproj"):
                path = after / name
                with self.subTest(name=name):
                    initial = path.read_bytes() if path.exists() else None
                    path.write_text("changed")
                    with self.assertRaisesRegex(ValueError, name):
                        check_starter(before, after)
                    if initial is None:
                        path.unlink()
                    else:
                        path.write_bytes(initial)


class MatchedEvidenceTests(TestCase):
    """Check campaign identity, metering, grade coverage and exact public patch reconstruction."""

    def test_pairing_and_grades(self):
        """Require the same assignments, fresh traces and evidence for every applicable schedule."""
        from cohesive_evals.evidence import read_json, sha
        from fresh_pause import DATA, FOLDER
        from verify_pause import panel

        old = read_json(FOLDER / "pins.json")
        new = read_json(DATA / "pins.json")
        for key in ("model", "budget", "seconds", "image", "controller", "binary", "order", "checkpoint"):
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(new["sdk"], SDK)
        for name, digest in new["hashes"].items():
            self.assertEqual(sha(FOLDER / name), digest)
        cases = list(panel(None))
        self.assertEqual(set(new["qualification"]["reference"]), set(cases))
        for grade in new["qualification"]["reference"].values():
            self.assertEqual(grade["kind"], "passed")
        for name, fault in old["qualification"]["controls"].items():
            current = new["qualification"]["controls"][name]
            for key in ("scenario", "assertion", "expected"):
                self.assertEqual(current[key], fault[key])

        prior = read_json(FOLDER / "results.json")
        rows = read_json(DATA / "results.json")
        self.assertEqual([row["slot"] for row in rows], new["order"])
        self.assertEqual(len({row["trace"] for row in prior + rows}), len(prior + rows))
        for before, row in zip(prior, rows, strict=True):
            self.assertEqual((before["slot"], before["reader"]), (row["slot"], row["reader"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(set(row["checks"]), set(cases))
            blocked = None
            for name in cases:
                result = row["checks"][name]
                if blocked:
                    self.assertEqual(result, dict(kind="blocked", prerequisite=blocked))
                elif result["kind"] == "build" or (name == cases[0] and result["kind"] == "setup"):
                    blocked = name
                else:
                    self.assertNotEqual(result["kind"], "blocked")

    def test_submissions(self):
        """Verify the original diff, including its generated snapshot, without private logs."""
        from hashlib import sha256
        import gzip

        from cohesive_evals.evidence import read_json
        from fresh_pause import DATA

        for row in read_json(DATA / "results.json"):
            patch = DATA / "submissions" / (row["slot"] + ".patch")
            # Public patches omit the one space in empty context lines, just as in #350.
            lines = patch.read_bytes().splitlines(keepends=True)
            raw = b"".join(b" \n" if line == b"\n" else line for line in lines)
            export = patch.with_suffix(".export.patch.gz")
            if export.exists():
                raw = gzip.decompress(export.read_bytes()) + raw
            self.assertEqual(sha256(raw).hexdigest(), row["patch"], row["slot"])
