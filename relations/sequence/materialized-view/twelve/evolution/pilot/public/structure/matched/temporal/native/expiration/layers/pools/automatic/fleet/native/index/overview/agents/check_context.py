"""Verify the automatic-context schedule, source allowlist, scores and archived usage."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from context_study import HERE, INDEX, LIMIT, prior, receipt, schedule, starter
from context_results import summary
from fleet import IDS


class ContextChecks(unittest.TestCase):
    """Reject prompt, starter, delivery or outcome drift across matched triples."""

    def test_inputs(self):
        """Compare every original file and validate the sole treatment addition."""
        parent = prior.HERE / "manifest.json"
        old = read_json(parent)
        data = read_json(HERE / "manifest.json")
        self.assertEqual(data, dict(old, records=data["records"], controller=data["controller"],
                                    previous=sha(parent), sealed=data["sealed"]))
        for root, doc in ((HERE, data), (prior.HERE, old)):
            for path, digest in doc["sealed"].items():
                self.assertEqual(sha(root / path), digest)
        parents = {r["name"]: r for r in old["records"]}
        self.assertEqual(len(data["records"]), 24)
        self.assertLessEqual(INDEX.stat().st_size, LIMIT)
        for slot, row in zip(schedule(), data["records"], strict=True):
            prev = parents[slot["name"].replace("Agents", "Cohesive")]
            files = dict(prev["files"])
            if slot["variant"] == "Agents":
                files["work/AGENTS.md"] = sha(INDEX)
            self.assertEqual(row, dict(prev, **slot, files=files))
            self.assertEqual(row["starter"], sha(starter(None, row)))

    def test_isolation(self):
        """Reject absent, inherited and altered instruction files before a turn."""
        with TemporaryDirectory() as folder:
            work = Path(folder)
            slots = {s["variant"]: s for s in schedule()}
            doc = "/work/AGENTS.md"
            for variant in ("Conventional", "Cohesive"):
                self.assertIsNone(receipt(slots[variant], work, [])["digest"])
                with self.assertRaises(ValueError):
                    receipt(slots[variant], work, [doc])
            target = slots["Agents"]
            (work / "AGENTS.md").write_bytes(INDEX.read_bytes())
            self.assertEqual(receipt(target, work, [doc])["digest"], sha(INDEX))
            for paths in ([], [doc, "/AGENTS.md"], None):
                with self.assertRaises(ValueError):
                    receipt(target, work, paths)
            (work / "AGENTS.md").write_text("drift")
            with self.assertRaises(ValueError):
                receipt(target, work, [doc])

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_archive(self):
        """Reconcile all checkpoints, model budgets, instruction receipts and source indicators."""
        plan = list(schedule())
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter),
              patch.object(check_expiry.study, "schedule", lambda: iter(plan))):
            check_expiry.ExpirationChecks.test_results(self)
        for slot, row in zip(plan, read_json(HERE / "delivery.json"), strict=True):
            enabled = slot["variant"] == "Agents"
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
