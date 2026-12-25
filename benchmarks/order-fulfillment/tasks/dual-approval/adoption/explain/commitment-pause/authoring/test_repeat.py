"""Exercise matched assignment, patch reconstruction and grading gates without author sessions."""
from hashlib import sha256
from pathlib import Path
import gzip
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
from repeat import FOLDER, HERE, IMAGE, MODEL, ORDER, files, reader, reconstruct, report, ticket
from test_pause import sealed_input
from verify_pause import panel


def submission_digest(folder, slot):
    """Reconstruct the original diff from the published source and optional compressed export."""
    patch = folder / "submissions" / (slot + ".patch")
    lines = patch.read_bytes().splitlines(keepends=True)
    # Public patches drop the single space on blank context lines.
    raw = b"".join(b" \n" if line == b"\n" else line for line in lines)
    export = patch.with_suffix(".export.patch.gz")
    if export.exists():
        raw = gzip.decompress(export.read_bytes()) + raw
    return sha256(raw).hexdigest()


class RepeatTests(TestCase):
    """Protect the source comparison and keep prerequisite failures visible."""

    def setUp(self):
        """Create a tiny frozen submission and its matching agent worktree."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.pins = {"digest": "new-reader"}
        self.slot = "2-cli"
        self.starter = self.root / "starter"
        self.starter.mkdir()
        (self.starter / "main.cs").write_text("before\n")
        self.work = self.root / "sessions" / self.slot / "work"
        self.work.mkdir(parents=True)
        (self.work / "main.cs").write_text("after\n")
        self.frozen = self.root / "frozen" / self.slot
        self.frozen.mkdir(parents=True)
        (self.frozen / "submission.patch").write_text(
            "--- a/main.cs\n+++ b/main.cs\n@@ -1 +1 @@\n-before\n+after\n")
        self.dispatch = dict(source=files(self.starter), prompt=ticket(), model=MODEL,
                             image=IMAGE, reader=self.pins["digest"])
        dump(self.frozen / "dispatch.json", self.dispatch)

    def test_fixed_assignment(self):
        """Use the same four ordered slots, ticket and budget without new author hints."""
        self.assertEqual(read_json(HERE / "pins.json")["order"], list(ORDER))
        self.assertEqual([reader(slot, self.pins) for slot in ORDER], ["", "new-reader", "new-reader", ""])
        self.assertIn("60,000", ticket())
        self.assertNotIn("explain --", ticket())
        with self.assertRaises(ValueError):
            reader("extra", self.pins)

    def test_wrong_reader(self):
        """Do not grade a CLI turn dispatched without the reader."""
        dump(self.frozen / "dispatch.json", {**self.dispatch, "reader": ""})
        with self.assertRaisesRegex(ValueError, "dispatch"):
            reconstruct(self.root, self.slot, self.pins)

    def test_tree_drift(self):
        """Compare a reconstructed patch with the frozen author work, including added files."""
        copy = reconstruct(self.root, self.slot, self.pins)
        self.assertEqual(files(copy), files(self.work))
        (copy / "extra.cs").write_text("unscored repair")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            reconstruct(self.root, self.slot, self.pins)

    def test_blocked(self):
        """Only the original stop conditions may explain omitted scenarios."""
        folder = self.root / "grades" / self.slot
        folder.mkdir(parents=True)
        args = SimpleNamespace(root=self.root, previous=None)
        first = folder / "control.authority.json"
        dump(first, dict(kind="behavioral", assertion="unauthorized"))
        with self.assertRaises(FileNotFoundError):
            report(args, self.slot, self.pins)
        for failure in ("build", "setup"):
            dump(first, dict(kind=failure))
            with patch("repeat.observations", return_value={}):
                grades = report(args, self.slot, self.pins)["checks"]
            self.assertEqual(grades["control.authority"]["kind"], failure)
            self.assertEqual(set(grades), set(panel(None)))
            self.assertEqual(sum(g["kind"] == "blocked" for g in grades.values()), 26)


class EvidenceTests(TestCase):
    """Check public evidence against both immutable assignments, without the private transcripts."""

    def test_controller_and_reference(self):
        """Only the planned SDK and starter inputs vary across the original and repeat."""
        from cohesive_evals.evidence import sha

        old = read_json(HERE / "pins.json")
        new = read_json(FOLDER / "pins.json")
        for key in ("model", "budget", "seconds", "image", "controller", "binary", "order", "checkpoint"):
            self.assertEqual(old[key], new[key], key)
        self.assertNotEqual(old["digest"], new["digest"])
        self.assertNotEqual(old["starter"]["tree"], new["starter"])
        for entry, folder in ((old, HERE), (new, FOLDER)):
            for name, digest in entry["hashes"].items():
                self.assertEqual(sha(sealed_input(folder, name)), digest, name)
        cases = new["qualification"]["reference"]
        self.assertEqual(set(panel(None)), set(cases))
        self.assertEqual({c["kind"] for c in cases.values()}, {"passed"})
        for name, prior in old["qualification"]["controls"].items():
            current = new["qualification"]["controls"][name]
            for key in ("scenario", "assertion", "expected", "observed"):
                self.assertEqual(prior[key], current[key], (name, key))

    def test_comparison(self):
        """Reassemble each original diff and enforce distinct author traces and complete grading."""
        prior = read_json(HERE / "results.json")
        rows = read_json(FOLDER / "results.json")
        self.assertEqual([r["slot"] for r in rows], list(ORDER))
        self.assertEqual(len({row["trace"] for row in prior + rows}), 8)
        for old, new in zip(prior, rows, strict=True):
            self.assertEqual((new["slot"], new["reader"]), (old["slot"], old["reader"]))
            self.assertEqual(new["charged"], new["uncached"] + new["output"])
            self.assertEqual(set(new["checks"]), set(panel(None)))
            self.assertEqual(new["stop"], "token-budget")
            self.assertEqual(submission_digest(FOLDER, new["slot"]), new["patch"])
        self.assertEqual(rows[0]["tree"], read_json(FOLDER / "pins.json")["starter"])
        self.assertEqual(rows[0]["changed"], [])
