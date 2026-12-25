"""Check the stage 24 factorial inputs, delivery receipts, outcomes and cache accounting."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from context_study import INDEX, LIMIT
from factorial_study import AUTO, HERE, VARIANTS, prior, schedule, starter
from factorial_results import cache_totals, contrasts, summary
from fleet import IDS


class FactorialChecks(unittest.TestCase):
    """Require unchanged parent packets except for the two assigned factors."""

    def test_inputs(self):
        """Verify all five cells against prior source, project and controller seals."""
        parent = prior.baseline.HERE / "manifest.json"
        old = read_json(parent)
        indexed = read_json(prior.HERE / "manifest.json")
        data = read_json(HERE / "manifest.json")
        self.assertEqual(data, dict(old, records=data["records"], controller=data["controller"],
                                    previous=sha(parent), sealed=data["sealed"]))
        for root, doc in ((HERE, data), (prior.baseline.HERE, old), (prior.HERE, indexed)):
            for path, digest in doc["sealed"].items():
                self.assertEqual(sha(root / path), digest)
        parents = {r["name"]: r for r in old["records"]}
        projects = {r["name"]: r["files"]["work/Search.csproj"] for r in indexed["records"]}
        self.assertEqual(len({r["name"] for r in data["records"]}), 40)
        self.assertLessEqual(INDEX.stat().st_size, LIMIT)
        for slot, row in zip(schedule(), data["records"], strict=True):
            key = f"{slot['arm']}-{slot['trial']}-{slot['repeat']}"
            prev = parents[key]
            files = dict(prev["files"])
            if slot["variant"] in ("Comment", "Both"):
                files["work/Search.csproj"] = projects[key]
            if slot["variant"] in ("Automatic", "Both"):
                files["work/AGENTS.md"] = sha(INDEX)
            self.assertEqual(row, dict(prev, **slot, files=files))
            self.assertEqual(row["starter"], sha(starter(None, row)))

    def test_effects(self):
        """Use asymmetric cells to catch sign errors and accidental inclusion of the control."""
        keys = ("used", "passed", "lines", "charged", "firstUncached", "laterUncached", "output")
        group = {v: dict.fromkeys(keys, n) for v, n in
                 zip(VARIANTS, [100, 2, 3, 6, 10], strict=True)}
        zero = {v: dict.fromkeys(keys, 0) for v in VARIANTS}
        self.assertEqual({k: e["charged"] for k, e in contrasts([group, zero]).items()},
                         dict(commentOnly=0.5, automaticOnly=2, commentWithAutomatic=2,
                              automaticWithComment=3.5, interaction=1.5))
        rows = [dict(firstCached=n, firstUncached=1, laterCached=0, laterUncached=0,
                     cached=n, uncached=1) for n in (0, 8)]
        self.assertEqual(cache_totals(rows)["first"]["reuse"], 0.8)
        self.assertIsNone(cache_totals(rows)["later"]["reuse"])

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_archive(self):
        """Reconcile all checkpoints, model budgets, instruction receipts and source indicators."""
        plan = list(schedule())
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter),
              patch.object(check_expiry.study, "schedule", lambda: iter(plan))):
            check_expiry.ExpirationChecks.test_results(self)
        for slot, row in zip(plan, read_json(HERE / "delivery.json"), strict=True):
            enabled = slot["variant"] in AUTO
            self.assertEqual(row, dict(name=slot["name"], sources=["/work/AGENTS.md"] if enabled else [],
                                       limit=LIMIT if enabled else 0, digest=sha(INDEX) if enabled else None))
        rows = read_json(HERE / "results/results.json")["runs"]
        for row, first in zip(rows, read_json(HERE / "initial_usage.json"), strict=True):
            self.assertEqual(first["name"], row["name"])
            self.assertTrue(0 <= first["cached"] <= first["input"])
            self.assertLessEqual(first["cached"], row["writing"]["cached"])
            self.assertLessEqual(first["input"] - first["cached"], row["writing"]["uncached"])
        expected = [(r["name"], p, r[p]["source"]) for r in rows for p in ("draft", "final")
                    if r[p]["kind"] == "passed"]
        for key, item in zip(expected, read_json(HERE / "measurements.json"), strict=True):
            self.assertEqual(key, (item["name"], item["phase"], item["source"]))
            self.assertTrue(0 <= item["allocatedBytes"] <= 16 * 1024 * 1024)
        names = [r["name"] for r in rows if r["arm"] == "Cohesive"]
        for name, item in zip(names, read_json(HERE / "adoption.json"), strict=True):
            self.assertEqual(name, item["name"])
            for phase in ("draft", "final"):
                text = (HERE / "results" / f"{name}-{phase}.cs").read_text()
                self.assertEqual(item[phase]["apiInSource"], "IncrementalGroups" in text)
        self.assertEqual(summary(), read_json(HERE / "summary.json"))


if __name__ == "__main__":
    unittest.main()
