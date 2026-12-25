"""Recompute the matched control and optimization and verify the acquisition change."""
import gzip
import json
import unittest

from report import HERE, read_json, report, sha

EVIDENCE = HERE / "evidence"


def replay(folder):
    """Recreate each report from the retained launches, including the warmup and sample contract."""
    raw = folder / "timings.json.gz"
    with gzip.open(raw) as stream:
        data = json.load(stream)
    summary = dict(rawSha256=sha(raw), **report(data))
    if summary != read_json(folder / "report.json"):
        raise ValueError(f"Inconsistent report in {folder}")
    return data["manifest"]


class Pushdown(unittest.TestCase):
    """Verify the frozen input comparison without asserting wall-clock thresholds."""

    def test_matched_builds(self):
        """Only the executable of the generic Rust host may change across the matrices."""
        baseline = replay(EVIDENCE)
        self.assertEqual(replay(EVIDENCE / "control"), baseline)
        new = replay(EVIDENCE / "pushdown")
        self.assertNotEqual(new["arms"]["lean-rust"]["build"], baseline["arms"]["lean-rust"]["build"])
        for manifest in (baseline, new):
            rust = manifest["arms"]["lean-rust"]
            self.assertEqual(rust["sources"].pop("runtime"), rust.pop("build"))
        self.assertEqual(new, baseline)

    def test_statement_snapshots(self):
        """Keep the same statement sequence and check the rows leaving the two catalog branches."""
        before = read_json(EVIDENCE / "control/plans.json")["lean-rust"]
        after = read_json(EVIDENCE / "pushdown/plans.json")["lean-rust"]
        for operation, reads in (("cancel", 2), ("duplicate", 2), ("balance", 1)):
            self.assertEqual(before[operation]["statements"], after[operation]["statements"])
            for evidence, expected in ((before, [1282]), (after, [1, 1])):
                plans = [p for p in evidence[operation]["plans"] if p["root"] == "Limit"]
                self.assertEqual(len(plans), reads)
                for plan in plans:
                    self.assertEqual([s["rows"] * s["loops"] for s in plan["scans"]
                                      if s["table"] == "entities"], expected)


if __name__ == "__main__":
    unittest.main()
