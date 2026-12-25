"""Audit the paired inputs, usage thresholds and independent scores without launching authors."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from author_report import ARMS, audit, read_json, unpack
from sources import HERE

DATA = HERE / "evidence/authoring"


class Authoring(unittest.TestCase):
    """Check retained measurements independently of private workspaces and controller logs."""

    def setUp(self):
        """Load a fresh budget-limited case for corruption tests."""
        self.arm = "lean-rust"
        self.record = read_json(DATA / self.arm / "record.json")
        self.patch = gzip.decompress((DATA / self.arm / "submission.patch.gz").read_bytes())

    def test_pilots(self):
        """All arms inherit the timed database and use the same controller and budget."""
        rows = read_json(DATA / "summary.json")
        with gzip.open(DATA.parent / "timings.json.gz") as stream:
            pins = json.load(stream)["manifest"]["arms"]
        controls = set()
        for arm in ARMS:
            folder = DATA / arm
            record = read_json(folder / "record.json")
            dispatch = record["dispatch"]
            self.assertEqual(dispatch["database"], pins[arm]["archive"])
            controls.add(tuple(dispatch[k] for k in ("controller", "execServer", "model", "effort", "seconds")))
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / arm
                unpack(folder, path)
                self.assertEqual(dispatch, read_json(path / "dispatch.json"))
                self.assertEqual(rows[arm], audit(arm, record, (path / "submission.patch").read_bytes()))
        self.assertEqual(len(controls), 1)
        self.assertEqual(rows[self.arm]["stop"], "token-budget")
        self.assertEqual(rows[self.arm]["independent"], "passed")

    def test_missing_update(self):
        """Dropping the crossing notification must invalidate the token claim."""
        self.record["updates"].pop()
        with self.assertRaisesRegex(ValueError, "usage"):
            audit(self.arm, self.record, self.patch)

    def test_changed_submission(self):
        """Require the graded patch even if the LOC would be unchanged."""
        with self.assertRaisesRegex(ValueError, "submission"):
            audit(self.arm, self.record, self.patch + b"\n")

    def test_partial_grade(self):
        """A missing race cannot earn a pass."""
        self.record["grade"]["scenarios"].pop()
        with self.assertRaisesRegex(ValueError, "ledger"):
            audit(self.arm, self.record, self.patch)


if __name__ == "__main__":
    unittest.main()
