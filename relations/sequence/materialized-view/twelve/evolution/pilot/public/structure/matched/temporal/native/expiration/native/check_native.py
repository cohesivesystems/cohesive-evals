"""Reconcile both stage 21 cohorts and verify the unchanged dispatch regression offline."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry as previous
from native_expiry import CHANGES, HERE, BASE, study, starter
from qualify_native import FAULTS
from read_scores import oracle, score


class NativeChecks(unittest.TestCase):
    """Require matched starters and preserve unsupported outcomes separately."""

    def test_inputs(self):
        """Compare every packet and dependency to its archived counterpart."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        self.assertEqual(current["sdk"], (HERE / "sdk.txt").read_text().strip())
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        for k in ("model", "tokens", "seconds", "binary", "image"):
            self.assertEqual(current[k], old[k])
        for arm, feed in old["feeds"].items():
            revised = current["feeds"][arm]
            self.assertEqual(feed.keys(), revised.keys())
            self.assertEqual({k for k in feed if revised[k] != feed[k]}, CHANGES if arm == "Cohesive" else set())
        for slot, row, prior in zip(study.schedule(), current["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == v == prior[k] for k, v in slot.items()))
            self.assertEqual(row["reference"], sha(HERE / (slot["arm"] + ".cs")))
            self.assertEqual(row["starter"], sha(starter(None, slot)))
            for k in ("starter", "scorer", "images", "positive", "control"):
                self.assertEqual(row[k], prior[k])
            self.assertEqual(row["positive"], dict(kind="passed", passed=77, reopened=True, failed=None))
            self.assertEqual(row["control"]["failed"], "EV-21-1")
            self.compare_files(row, prior)

    def compare_files(self, row, prior):
        """Only the appended guide may differ on the Cohesive arm."""
        self.assertEqual(row["files"].keys(), prior["files"].keys())
        changed = {k for k, v in row["files"].items() if prior["files"][k] != v}
        self.assertEqual(changed, {"work/SDK.md"} if row["arm"] == "Cohesive" else set())

    def test_reading(self):
        """Recompute exact predictions on the original questions."""
        current = read_json(HERE / "reading.json")
        old = read_json(BASE / "reading.json")
        results = read_json(HERE / "reviews.json")
        authors = read_json(HERE / "manifest.json")
        self.assertEqual(current["adapter"], sha(HERE / "read_native.py"))
        self.assertEqual(current["previous"], sha(BASE / "reading.json"))
        self.assertEqual(current["answers"], oracle())
        self.assertEqual(results["manifest"], sha(HERE / "reading.json"))
        for row, prior, author, result in zip(current["records"], old["records"], authors["records"],
                                              results["runs"], strict=True):
            self.compare_files(row, prior)
            self.assertEqual(row["name"], result["name"])
            self.assertEqual(row["name"], author["name"])
            self.assertEqual(row["files"]["work/Search.cs"], author["starter"])
            self.assertEqual(row["files"].get("work/SDK.md"), author["files"].get("work/SDK.md"))
            self.assertEqual(score(result["answer"]), result["grade"])
            self.assertEqual(result["charged"], result["uncached"] + result["output"])
            self.assertEqual(result["stop"], "completed")
            self.assertEqual(result["fileChanges"], 0)

    def test_dispatch(self):
        """Bind the replay to the old runtime failure, with no source edits."""
        record = read_json(HERE / "dispatch.json")
        old = read_json(BASE / "results/results.json")
        run, = [r for r in old["runs"] if r["name"] == "Cohesive-1-1"]
        self.assertEqual(run["final"]["kind"], "runtime")
        self.assertEqual(record["source"], run["final"]["source"])
        self.assertEqual(record["outcome"], dict(kind="passed", passed=77, reopened=True, failed=None))

    def test_faults(self):
        """Rebuild the five mutated references from their sealed sources."""
        with patch.object(previous, "HERE", HERE), patch.object(previous, "FAULTS", FAULTS):
            previous.ExpirationChecks.test_faults(self)

    def test_results(self):
        """Apply the same checkpoint, token, scope and outcome checks as the first cohort."""
        with patch.object(previous, "HERE", HERE):
            previous.ExpirationChecks.test_results(self)

    def test_single_edit(self):
        """Verify the entire one-line replacement against each inherited program."""
        for slot in study.schedule():
            if slot["arm"] == "Cohesive":
                expected = starter(None, slot).read_text().replace(
                    "a.AssignedAt, n => n.EffectiveFrom);", "a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);")
                for phase in ("draft", "final"):
                    path = HERE / "results" / (slot["name"] + "-" + phase + ".cs")
                    self.assertEqual(expected, path.read_text())

    def test_replay(self):
        """Verify that every blocked checkpoint was replayed once, without replacing its grade."""
        results = read_json(HERE / "results/results.json")
        replay = read_json(HERE / "replay.json")
        self.assertEqual(replay["manifest"], results["manifest"])
        self.assertEqual(replay["extension"], sha(HERE / "replay_native.py"))
        self.assertEqual(replay["script"], sha(BASE / "../../replay_time.py"))
        blocked = {r["name"] + "-" + phase: r[phase]["source"] for r in results["runs"]
                   for phase in ("draft", "final") if r[phase]["kind"] == "unsupported"}
        self.assertEqual(len(replay["rows"]), 7)
        for row in replay["rows"]:
            self.assertEqual(row["outcome"], dict(kind="passed", passed=77, reopened=True, failed=None))
            for checkpoint in row["checkpoints"]:
                self.assertEqual(blocked.pop(checkpoint), row["source"])
        self.assertFalse(blocked)


if __name__ == "__main__":
    unittest.main()
