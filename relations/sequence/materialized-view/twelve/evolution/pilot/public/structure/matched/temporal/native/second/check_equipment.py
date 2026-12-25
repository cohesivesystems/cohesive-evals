"""Verify the assignment study and all archived application files offline."""
from hashlib import sha256
import unittest

from cohesive_evals.evidence import read_json, sha
from equipment import HERE, IDS, PRIOR, starter
from equipment_faults import FAULTS
from equipment_study import study
from evidence import scope
from visibility import replace


class EquipmentChecks(unittest.TestCase):
    """Validate qualification, paired inputs and reported outcomes without provider access."""

    def test_inputs(self):
        """Require only the stage-specific packet edits, with one qualified source per pair."""
        current = read_json(HERE / "manifest.json")
        parent = read_json(PRIOR / "manifest.json")
        self.assertEqual(current["previous"], sha(PRIOR / "manifest.json"))
        for key in ("sdk", "model", "image", "binary", "tokens", "seconds", "feeds"):
            self.assertEqual(current[key], parent[key])
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        self.assertEqual(len(set(IDS)), 71)
        self.assertEqual(len({r["scorer"] for r in current["records"]}), 1)
        pairs = {}
        for slot, row, prior in zip(study.schedule(), current["records"], parent["records"], strict=True):
            self.assertTrue(all(row[k] == v == prior[k] for k, v in slot.items()))
            self.assertEqual(row["images"], prior["images"])
            self.assertEqual(row["starter"], sha(starter(HERE.parents[2], slot)))
            self.assertEqual(row["starter"], row["files"]["work/Search.cs"])
            self.assertEqual(row["files"], pairs.setdefault((row["arm"], row["trial"]), row["files"]))
            self.assertEqual(row["files"].keys(), prior["files"].keys())
            self.assertEqual({k for k, v in row["files"].items() if prior["files"][k] != v},
                             {"work/Search.cs", "work/Contract.cs", "work/SchemaChanges.cs", "prompt.md"})
            self.assertEqual(row["reference"], sha(HERE / (row["arm"] + ".cs")))
            self.assertEqual(row["positive"], dict(kind="passed", passed=71, reopened=True, failed=None))
            self.assertEqual(row["control"], dict(kind="behavior", passed=65, reopened=None, failed="EV-20-1"))
        self.assertEqual(len(pairs), 8)

    def test_faults(self):
        """Recreate every seeded source and require the intended first failure."""
        for fault, grade in zip(FAULTS, read_json(HERE / "faults.json"), strict=True):
            name, arm, check, before, after = fault
            mutated = replace((HERE / (arm + ".cs")).read_text(), before, after)
            self.assertEqual(sha256(mutated.encode()).hexdigest(), grade["source"])
            self.assertEqual((name, arm, check), (grade["name"], grade["arm"], grade["failed"]))

    def test_results(self):
        """Reconcile both sealed checkpoints and keep blocked outcomes separate."""
        results = read_json(HERE / "results/results.json")
        self.assertEqual(results["manifest"], sha(HERE / "manifest.json"))
        for slot, row in zip(study.schedule(), results["runs"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            self.assertEqual(row["charged"], row["writing"]["charged"] + row["review"]["charged"])
            self.assertEqual(row["seal"]["source"], row["draft"]["source"])
            self.assertEqual(row["stop"], "token-budget" if row["charged"] >= study.CALIBRATION.limit else "completed")
            self.assertLessEqual(row["seconds"], study.author_session.SECONDS)
            for phase in ("draft", "final"):
                grade = row[phase]
                path = HERE / "results" / (row["name"] + "-" + phase + ".cs")
                self.assertEqual(grade["source"], sha(path))
                self.assertEqual(grade["scope"], scope(starter(HERE.parents[2], slot), path))
                if grade["kind"] == "passed":
                    self.assertTrue(grade["reopened"])
                    self.assertEqual(grade["passed"], len(IDS))
                    self.assertIsNone(grade["failed"])
                elif grade["kind"] == "behavior":
                    self.assertEqual(IDS[grade["passed"]], grade["failed"])
                else:
                    self.assertIn(grade["kind"], ("unsupported", "build", "runtime", "readback"))
                    self.assertIsNone(grade["failed"])


if __name__ == "__main__":
    unittest.main()
