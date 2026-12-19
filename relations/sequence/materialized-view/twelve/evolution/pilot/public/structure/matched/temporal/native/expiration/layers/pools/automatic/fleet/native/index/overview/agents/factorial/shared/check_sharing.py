"""Verify stage 25 parent pairing, control outcomes and the optional author archive offline."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from sharing import FAULTS, HERE, IDS, fleet, parent, schedule, starter
from sharing_results import summary


class SharingChecks(unittest.TestCase):
    """Preserve each parent, sealed settings and the exact grade prefix."""

    def test_inputs(self):
        """Only Search.cs and the task prompt should differ from the matched parent."""
        data = read_json(HERE / "manifest.json")
        path = parent.HERE / "manifest.json"
        old = read_json(path)
        self.assertEqual(data, dict(old, previous=sha(path), sealed=data["sealed"], records=data["records"]))
        for key, digest in data["sealed"].items():
            self.assertEqual(sha(HERE / key), digest)
        parents = {row["name"]: row for row in old["records"]
                   if row["variant"] in ("Conventional", "Automatic")}
        self.assertEqual(set(parents), {r["name"] for r in data["records"]})
        self.assertEqual(len(data["records"]), 16)
        refs = read_json(HERE / "references.json")
        for slot, row in zip(schedule(), data["records"], strict=True):
            prior = parents[slot["name"]]
            self.assertTrue(all(row[k] == prior[k] == v for k, v in slot.items()))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            self.assertEqual(row["starter"], row["files"]["work/Search.cs"])
            self.assertEqual(set(row["files"]), set(prior["files"]))
            self.assertEqual({k for k, v in row["files"].items() if prior["files"][k] != v},
                             {"work/Search.cs", "prompt.md"})
            self.assertEqual("work/AGENTS.md" in row["files"], row["arm"] == "Cohesive")
            self.assertEqual(row["images"], prior["images"])
            self.assertEqual(row["positive"], dict(kind="passed", passed=101, failed=None, reopened=True))
            self.assertEqual(row["control"]["passed"], 95)
            self.assertEqual(row["control"]["failed"], "EV-25-1")
            ref = refs[row["arm"]]
            self.assertEqual(ref["source"], row["reference"])
            self.assertEqual(ref["scorer"], row["scorer"])
            self.assertTrue(0 < ref["bytes25"] <= 16 * 1024 * 1024)

    def test_faults(self):
        """Require seeded defects to fail at the intended new obligations."""
        for fault, row in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            self.assertEqual(fault[:3], (row["name"], row["arm"], row["failed"]))

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_results(self):
        """Reconcile source hashes, delivery, budget, score prefixes and allocation measurements."""
        plan = list(schedule())
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter),
              patch.object(check_expiry.study, "schedule", lambda: iter(plan))):
            check_expiry.ExpirationChecks.test_results(self)
        for slot, receipt in zip(plan, read_json(HERE / "delivery.json"), strict=True):
            enabled = slot["arm"] == "Cohesive"
            self.assertEqual(receipt, dict(name=slot["name"], limit=parent.context.LIMIT if enabled else 0,
                                           sources=["/work/AGENTS.md"] if enabled else [],
                                           digest=sha(parent.context.INDEX) if enabled else None))
        runs = read_json(HERE / "results/results.json")["runs"]
        keys = [(r["name"], p, r[p]["source"]) for r in runs for p in ("draft", "final")
                if r[p]["kind"] == "passed"]
        for key, row in zip(keys, read_json(HERE / "measurements.json"), strict=True):
            self.assertEqual(key, (row["name"], row["phase"], row["source"]))
            for field in ("snapshotBytes", "allocatedBytes"):
                self.assertTrue(0 <= row[field] <= 16 * 1024 * 1024)
        data = summary()
        self.assertEqual(data, read_json(HERE / "summary.json"))
        pairs = {(p["trial"], p["repeat"]): p for p in data["pairs"]}
        for slot in plan:
            original = fleet.starter(None, slot)
            final = HERE / "results" / (slot["name"] + "-final.cs")
            direct = check_expiry.scope(original, final)
            cell = pairs[slot["trial"], slot["repeat"]][slot["arm"]]
            self.assertEqual(cell["cumulativeLines"], direct["added"] - direct["removed"])


if __name__ == "__main__":
    unittest.main()
