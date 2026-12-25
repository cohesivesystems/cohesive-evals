"""Check native study receipts and matched source changes offline without private session logs."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from evidence import scope
from native_study import HERE, baseline, qualify_native, starter, study
import replay_time
from temporal import IDS


class NativeChecks(unittest.TestCase):
    """Audit the paired inputs, checkpoints and separate diagnostic coverage."""

    def test_packets(self):
        """Hold conventional inputs constant and isolate permitted guide and binary changes."""
        frozen = read_json(HERE / "manifest.json")
        old = read_json(baseline.HERE / "manifest.json")
        receipt = read_json(qualify_native.HERE / "qualification.json")
        self.assertEqual(frozen["previous"], sha(baseline.HERE / "manifest.json"))
        self.assertEqual(frozen["sdk"], receipt["sdk"])
        for path, digest in frozen["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        old["feeds"]["Cohesive"].update(receipt["replacements"])
        for key in ("image", "model", "tokens", "seconds", "binary", "feeds"):
            self.assertEqual(frozen[key], old[key])
        pairs = {}
        for slot, row, prior in zip(study.schedule(), frozen["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            self.assertEqual(row["starter"], sha(starter(baseline.HERE.parent, slot)))
            self.assertEqual(row["files"], pairs.setdefault((slot["arm"], slot["trial"]), row["files"]))
            if slot["arm"] == "Cohesive":
                self.assertNotEqual(row["files"]["work/SDK.md"], prior["files"]["work/SDK.md"])
                prior["files"]["work/SDK.md"] = row["files"]["work/SDK.md"]
                prior["reference"] = receipt["references"]["Cohesive"]["source"]
            self.assertEqual(row, prior)

    def check_grade(self, outcome):
        """Require an exact prefix, distinguishing unsupported or setup outcomes from defects."""
        if outcome["kind"] == "passed":
            self.assertTrue(outcome["reopened"])
            self.assertEqual(outcome["passed"], len(IDS))
            self.assertIsNone(outcome["failed"])
        elif outcome["kind"] == "behavior":
            self.assertEqual(IDS[outcome["passed"]], outcome["failed"])
        else:
            self.assertIn(outcome["kind"], ("build", "runtime", "unsupported", "readback"))
            self.assertIsNone(outcome["failed"])

    def test_results(self):
        """Recompute application diffs and match each diagnostic to its blocked source exactly once."""
        archive = read_json(HERE / "results/results.json")
        replay = read_json(HERE / "replay.json")
        self.assertEqual(archive["manifest"], sha(HERE / "manifest.json"))
        self.assertEqual(replay["manifest"], archive["manifest"])
        self.assertEqual(replay["script"], sha(Path(replay_time.__file__)))
        blocked = {}
        for slot, row in zip(study.schedule(), archive["runs"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            self.assertEqual(row["seal"]["source"], row["draft"]["source"])
            self.assertEqual(row["charged"], row["writing"]["charged"] + row["review"]["charged"])
            self.assertEqual(row["stop"], "token-budget" if row["charged"] >= study.CALIBRATION.limit else "completed")
            self.assertLessEqual(row["seconds"], study.author_session.SECONDS)
            for phase in ("draft", "final"):
                name = row["name"] + "-" + phase
                path = HERE / "results" / (name + ".cs")
                outcome = row[phase]
                self.assertEqual(sha(path), outcome["source"])
                self.assertEqual(scope(starter(baseline.HERE.parent, slot), path), outcome["scope"])
                self.check_grade(outcome)
                if outcome["kind"] == "unsupported":
                    blocked[name] = outcome["source"]
        for group in replay["rows"]:
            self.check_grade(group["outcome"])
            for name in group["checkpoints"]:
                self.assertEqual(blocked.pop(name), group["source"])
        self.assertFalse(blocked)


if __name__ == "__main__":
    unittest.main()
