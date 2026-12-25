"""Check the committed performance matrix and guard against accidental partial credits."""
import gzip
import json
import unittest

from report import ARMS, HERE, read_json, report, sha

EVIDENCE = HERE / "evidence"


class Matched(unittest.TestCase):
    """Exercise the evidence reader on raw measurements and damaged controls."""

    def setUp(self):
        """Re-read measurements for each mutation."""
        self.path = EVIDENCE / "timings.json.gz"
        self.data = json.loads(gzip.decompress(self.path.read_bytes()))

    def test_replay(self):
        """Recompute all statistics and check the separately collected execution plans."""
        self.assertEqual(dict(rawSha256=sha(self.path), **report(self.data)), read_json(EVIDENCE / "report.json"))
        traces = read_json(EVIDENCE / "plans.json")
        for arm in ARMS:
            for kind in ("cancel", "duplicate", "balance"):
                self.assertTrue(traces[arm][kind]["plans"])

    def test_missing_sample(self):
        """A partial run cannot earn a faster result."""
        self.data["0-cohesive"][0]["samplesNs"].pop()
        with self.assertRaisesRegex(ValueError, "samples"):
            report(self.data)

    def test_wrong_archive(self):
        """Mismatched carried state must fail before reporting a timing."""
        self.data["manifest"]["arms"]["lean-rust"]["archive"] = "other"
        with self.assertRaisesRegex(ValueError, "Checkpoint"):
            report(self.data)

    def test_mismatched_concurrency(self):
        """Never pool different client counts."""
        self.data["1-conventional"][3]["clients"] = 1
        with self.assertRaisesRegex(ValueError, "Cell"):
            report(self.data)


if __name__ == "__main__":
    unittest.main()
