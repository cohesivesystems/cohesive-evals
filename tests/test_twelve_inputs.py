"""Validate the checked-in mixed-store reference schedule and its inputs without Docker."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha


ROOT = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
CASE = ROOT / "twelve"


class TwelveInputTests(unittest.TestCase):
    """Guard reference and control coverage independently of reported pass flags."""

    def test_qualification(self):
        """Require both full schedules and exact failure points for each skipped delivery."""
        report = read_json(CASE / "qualified.json")
        self.assertTrue(report["passed"])
        cases = report["conditions"]["cases"]
        self.assertEqual(len(cases), 6)
        checks = "page collections shared late chain reassign move retry recovery overflow rebuild".split()
        for arm in ("conventional", "cohesive"):
            self.assertEqual(cases[arm + "_reference"], {"passed": checks, "failed": None})
            for control, target in (("drop_type", "chain"), ("drop_move", "move")):
                record = cases[f"{arm}_{control}"]
                self.assertEqual(record["passed"], checks[:checks.index(target)])
                self.assertEqual(record["failed"], target)
                self.assertEqual(record["reason"], "affected roots")

    def test_sources(self):
        """Require fresh qualification after edits to the contract, references or scorer."""
        sources = [CASE / "qualify.py", ROOT / "scorer/Probe.cs", ROOT / "LoadSearch.csproj", ROOT / "sdk/SHA256SUMS"]
        sources.append(CASE / "Contract.cs")
        for folder in ("references", "scorer"):
            sources.extend((CASE / folder).glob("*.cs"))
        sources.extend((ROOT / "locks").glob("*.json"))
        recorded = read_json(CASE / "qualified.json")["conditions"]["inputs"]
        self.assertEqual(recorded, {str(p.relative_to(ROOT)): sha(p) for p in sources})

    def test_measurements(self):
        """Require all alternating pairs and complete observations against the qualified inputs."""
        report = read_json(CASE / "benchmark.json")["conditions"]
        self.assertEqual(report["qualification"], sha(CASE / "qualified.json"))
        self.assertEqual(report["runner"], sha(CASE / "benchmark.py"))
        self.assertEqual(report["workload"], sha(CASE / "benchmark/Program.cs"))
        arms = ["Conventional", "Cohesive"]
        expected = [(i, arm) for i in range(6) for arm in (arms[::-1] if i % 2 else arms)]
        self.assertEqual([(r["pair"], r["arm"]) for r in report["runs"]], expected)
        for run in report["runs"]:
            self.assertGreater(run["peakBytes"], 0)
            samples = run["samples"]
            self.assertEqual([(s["mode"], s["roots"]) for s in samples],
                             [("rebuild", 512), ("single", 1), ("group", 64)])
            for sample in samples:
                for field in ("ms", "allocated", "selects", "rows", "finds", "returned"):
                    self.assertGreater(sample[field], 0)
