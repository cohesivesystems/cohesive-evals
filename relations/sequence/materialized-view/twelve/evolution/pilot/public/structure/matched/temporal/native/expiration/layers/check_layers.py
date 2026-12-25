"""Verify stage 22 evidence and measure cumulative production change without live services."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from evidence import scope
from layers import BASE, HERE, IDS, starter
from layer_study import study
from qualify_layers import FAULTS
from read_layers import oracle
import read_scores
import review21


def cumulative():
    """Measure each final directly against its own stage 20 ancestor, counting both repeats."""
    rows = []
    for slot in study.schedule():
        name = slot["name"]
        base = review21.starter(None, slot)
        parent = starter(None, slot)
        final = HERE / "results" / (name + "-final.cs")
        rows.append(dict(name=name, ancestor=sha(base), parent=sha(parent), source=sha(final),
                         first=scope(base, parent), combined=scope(base, final)))
    return rows


class LayerChecks(unittest.TestCase):
    """Reconcile qualification, independent predictions and checkpoint provenance."""

    def test_inputs(self):
        """Confirm the frozen SDK, support files, repeat pairing and inherited pass prefix."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        for key in ("model", "tokens", "seconds", "binary", "image", "sdk", "feeds"):
            self.assertEqual(current[key], old[key])
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        self.assertEqual(len(set(IDS)), 84)
        pairs = {}
        for slot, row, prior in zip(study.schedule(), current["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == v == prior[k] for k, v in slot.items()))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            self.assertEqual(row["starter"], row["files"]["work/Search.cs"])
            self.assertEqual(row["files"], pairs.setdefault((slot["arm"], slot["trial"]), row["files"]))
            self.assertEqual(row["reference"], sha(HERE / (slot["arm"] + ".cs")))
            self.assertEqual(row["images"], prior["images"])
            self.assertEqual(row["files"].keys(), prior["files"].keys())
            self.assertEqual({k for k, v in row["files"].items() if prior["files"][k] != v},
                             {"work/Search.cs", "work/Contract.cs", "work/SchemaChanges.cs", "prompt.md"})
            self.assertEqual(row["positive"], dict(kind="passed", passed=84, reopened=True, failed=None))
            self.assertEqual(row["control"], dict(kind="behavior", passed=77, reopened=None, failed="EV-22-1"))
        self.assertEqual(len(pairs), 8)

    def test_faults(self):
        """Recreate every mutation and verify its source and intended first failing check."""
        with patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "FAULTS", FAULTS):
            check_expiry.ExpirationChecks.test_faults(self)

    def test_reading(self):
        """Rescore each prediction exactly, preserving malformed responses as ungraded."""
        inputs = read_json(HERE / "reading.json")
        results = read_json(HERE / "reviews.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(inputs["previous"], sha(BASE / "manifest.json"))
        self.assertEqual(inputs["adapter"], sha(HERE / "read_layers.py"))
        self.assertEqual(inputs["script"], sha(review21.HERE / "review21.py"))
        self.assertEqual(results["manifest"], sha(HERE / "reading.json"))
        self.assertEqual(inputs["answers"], oracle())
        prompt = (HERE / "questions.md").read_bytes() + b"\n" + (HERE / "requirement.md").read_bytes()
        for packet, prior, result in zip(inputs["records"], old["records"], results["runs"], strict=True):
            self.assertEqual(packet["name"], prior["name"])
            self.assertEqual(packet["name"], result["name"])
            expected = {k: v for k, v in prior["files"].items() if k in ("work/Contract.cs", "work/SDK.md")}
            expected["prompt.md"] = sha256(prompt).hexdigest()
            expected["work/Search.cs"] = sha(starter(None, prior))
            self.assertEqual(packet["files"], expected)
            with patch.object(read_scores, "oracle", oracle):
                self.assertEqual(read_scores.score(result["answer"]), result["grade"])
            self.assertEqual(result["charged"], result["uncached"] + result["output"])
            self.assertEqual(result["stop"], "completed")
            self.assertEqual(result["fileChanges"], 0)

    def test_results(self):
        """Check all sources, grading prefixes, budgets, scope and cumulative measurements."""
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter)):
            check_expiry.ExpirationChecks.test_results(self)
        self.assertEqual(read_json(HERE / "cumulative.json"), cumulative())


if __name__ == "__main__":
    unittest.main()
