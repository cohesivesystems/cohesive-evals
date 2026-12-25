"""Check benchmark pairing, data sizes and the retained secondary access path offline."""
import gzip
import json
import unittest

from index_report import HERE, read_json, report, sha

EVIDENCE = HERE / "evidence/indexes"


class IndexScale(unittest.TestCase):
    """Exercise the raw report replay and corrupt the inputs to check rejection."""

    def setUp(self):
        """Load fresh trials so evidence mutations remain local to each test."""
        self.path = EVIDENCE / "trials.json.gz"
        with gzip.open(self.path) as stream:
            self.data = json.load(stream)

    def test_replay(self):
        """Rebuild all statistics from complete pairs with the pinned benchmark inputs."""
        self.assertEqual(dict(rawSha256=sha(self.path), **report(self.data)), read_json(EVIDENCE / "report.json"))

    def test_unpaired_trial(self):
        """Losing one trial must invalidate the comparison."""
        self.data["trials"].pop()
        with self.assertRaises(ValueError):
            report(self.data)

    def test_wrong_size(self):
        """Check actual distractor counts on the unindexed scan."""
        self.data["trials"][0]["scans"][0]["filtered"] -= 1
        with self.assertRaisesRegex(ValueError, "size"):
            report(self.data)

    def test_other_index(self):
        """A different physical access path cannot be reported as the declared index."""
        row = next(r for r in self.data["trials"] if any("bitmapIndexes" in s for s in r["scans"]))
        row["indexes"][0]["name"] = "other"
        with self.assertRaisesRegex(ValueError, "bitmap"):
            report(self.data)


if __name__ == "__main__":
    unittest.main()
