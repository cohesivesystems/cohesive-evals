"""Validate the checked-in mixed-store reference schedule and its inputs without Docker."""
from hashlib import sha256
from importlib import import_module
from itertools import permutations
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
        self.assertEqual(report["qualification"], sha(CASE / "qualified-original.json"))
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

    def test_submissions(self):
        """Match each provider pair to stage six and verify the fail-fast grade and source."""
        author = import_module("relations.sequence.materialized-view.pilot.author")
        results = CASE / "results"
        report = read_json(results / "results.json")
        self.assertEqual(report["package"], sha(author.PACKAGE))
        checks = "page collections shared late chain reassign move retry recovery overflow rebuild".split()
        self.assertEqual(len(report["runs"]), 4)
        for arm in author.ARMS:
            start = author.materialize(ROOT / "references" / f"{arm}.cs", 6)
            pair = [r for r in report["runs"] if r["arm"] == arm]
            self.assertCountEqual([r["provider"] for r in pair], ["gpt", "claude"])
            for field in ("prompt", "inputs"):
                self.assertEqual(pair[0][field], pair[1][field])
            for r in pair:
                self.assertEqual(r["stage"], 7)
                self.assertEqual(r["initial"], sha256(start.encode()).hexdigest())
                self.assertEqual(r["charged"], r["uncached"] + r["output"])
                self.assertEqual(r["stop"] == "token-budget", r["charged"] >= 60_000)
                self.assertEqual(r["source"], sha(results / f"7-{r['provider']}-{arm}.cs"))
                verdict = r["verdicts"]
                if r["kind"] == "passed":
                    self.assertEqual(verdict, {"passed": checks, "failed": None})
                elif r["kind"] == "behavior":
                    self.assertEqual(verdict["passed"], checks[:checks.index(verdict["failed"])])
                else:
                    self.assertIsNone(verdict)

    def test_qualification_archive(self):
        """Require unchanged outcomes and inputs apart from the documented scorer edits."""
        old = read_json(CASE / "qualified-original.json")
        batches = read_json(CASE / "qualified-batches.json")
        scan = read_json(CASE / "qualified-scan.json")
        new = read_json(CASE / "qualified.json")
        probe = "scorer/Probe.cs"
        old["conditions"]["inputs"][probe] = batches["conditions"]["inputs"][probe]
        self.assertEqual(old, batches)
        for path in (probe, "twelve/scorer/Program.cs"):
            batches["conditions"]["inputs"][path] = scan["conditions"]["inputs"][path]
        self.assertEqual(batches, scan)
        scan["conditions"]["inputs"][probe] = new["conditions"]["inputs"][probe]
        self.assertEqual(scan, new)

    def test_sdk_comparison(self):
        """Check the balanced series and the example-only intervening commit."""
        siblings = read_json(CASE / "comparison.json")["conditions"]
        postgres = read_json(CASE / "postgres-comparison.json")["conditions"]
        self.assertEqual(siblings["revisions"]["candidate"], postgres["revisions"]["parent"])
        self.check_comparison(siblings, "qualified-original.json")
        self.check_comparison(postgres, "qualified-batches.json")
        scan = read_json(CASE / "scan-comparison.json")["conditions"]
        # The recovery example changed after the batching run. The SDK tree stayed identical.
        self.assertEqual(scan["revisions"]["parent"], "ab3f1c1ee03d96dc191bb02a83b30f7283c9a1b6")
        # One ordered scan removes 26 point queries returning 512 roots.
        scan_savings = {"rebuild": (26, 512)}
        self.check_comparison(scan, "qualified-scan.json", scan_savings)
        overlap = read_json(CASE / "scan-overlap.json")["conditions"]
        self.assertEqual(scan["revisions"], overlap["revisions"])
        self.check_comparison(overlap, "qualified-scan.json", scan_savings)
        joins = read_json(CASE / "joins-comparison.json")["conditions"]
        self.assertEqual(scan["revisions"]["candidate"], joins["revisions"]["parent"])
        # Four shared SQL targets each used one SELECT and one result row per page.
        savings = {
            "rebuild": (104, 104), "single": (4, 4), "group": (16, 16)
        }
        self.check_comparison(joins, "qualified.json", savings)
        revised = read_json(CASE / "joins-review.json")["conditions"]
        self.assertEqual(revised["revisions"]["parent"], joins["revisions"]["parent"])
        self.assertEqual(revised["revisions"]["candidate"], "46e8753d5294ffc56c329d2c2b9c71a996d73b87")
        self.check_comparison(revised, "qualified.json", savings, explicit_baseline=True)

        fresh = read_json(CASE / "fresh-comparison.json")["conditions"]
        self.assertEqual(scan["revisions"]["candidate"], fresh["revisions"]["parent"])
        self.check_comparison(fresh, "qualified.json")
        repeat = read_json(CASE / "fresh-repeat.json")["conditions"]
        self.assertEqual(fresh["revisions"], repeat["revisions"])
        self.check_comparison(repeat, "qualified.json")

    def check_comparison(self, report, qualification, savings=None, *, explicit_baseline=False):
        """Check a series against its own qualification, schedule and source traffic."""
        # Earlier series used the runner at 075eb5d7 before explicit baseline selection.
        runner = sha(CASE / "compare.py") if explicit_baseline else (
            "d8804b01dc57a7579f2f780fa614bd3f61a7d8b201f1f28694eaea3cbaebbdba")
        self.assertEqual(report["inputs"]["compare.py"], runner)
        for path, digest in report["inputs"].items():
            if path == "compare.py":
                continue
            source = qualification if path == "qualified.json" else path
            self.assertEqual(sha(CASE / source), digest)
        cases = read_json(CASE / qualification)["conditions"]["cases"]
        self.assertEqual(set(report["revisions"]), {"parent", "candidate"})
        self.assertNotEqual(report["revisions"]["parent"], report["revisions"]["candidate"])
        for arm in report["revisions"]:
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(report["cases"][f"{arm}_{mode}"], cases[f"cohesive_{mode}"])
        orders = permutations(("conventional", "parent", "candidate"))
        expected = [(i, arm) for i, order in enumerate(orders) for arm in order]
        self.assertEqual([(r["round"], r["arm"]) for r in report["runs"]], expected)
        traffic = {}
        for run in report["runs"]:
            self.assertEqual([(s["mode"], s["roots"]) for s in run["samples"]],
                             [("rebuild", 512), ("single", 1), ("group", 64)])
            for sample in run["samples"]:
                self.assertGreater(sample["allocated"], 0)
                self.assertGreater(sample["ms"], 0)
                key = (run["arm"] == "conventional", sample["mode"])
                values = tuple(sample[k] for k in ("selects", "rows", "finds", "returned"))
                if savings and run["arm"] == "candidate":
                    calls_saved, rows_saved = savings.get(sample["mode"], (0, 0))
                    selects, rows, finds, returned = values
                    values = (selects + calls_saved, rows + rows_saved, finds, returned)
                self.assertEqual(values, traffic.setdefault(key, values))
