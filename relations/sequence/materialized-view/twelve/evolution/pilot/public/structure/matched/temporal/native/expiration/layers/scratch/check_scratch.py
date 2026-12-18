"""Verify that no prebuilt verification support or answers entered the from-scratch packets."""
import json
import unittest
from unittest.mock import patch

import read_scores
from scratch_results import lines, summary

from cohesive_evals.evidence import read_json, sha
from replay_checks import attempts, classify
from scratch_study import HERE, PARENT, lab, schedule
import read_layers


class ScratchChecks(unittest.TestCase):
    """Match every application and dependency to its original sealed artifact."""

    def test_packets(self):
        """Require the exact ordinary project inventory and the same sixteen source pairs."""
        current = read_json(HERE / "manifest.json")
        previous = read_json(PARENT / "manifest.json")
        self.assertEqual(current["previous"], sha(PARENT / "manifest.json"))
        for field in ("binary", "model", "tokens", "seconds", "image", "sdk", "postgres", "feeds"):
            self.assertEqual(current[field], previous[field])
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        originals = read_json(lab.BASE / "manifest.json")
        controls = read_json(HERE / "controls.json")
        self.assertEqual(len(controls), 8)
        prompts = {}
        for slot, row in zip(schedule(), current["records"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            parent, = [r for r in previous["records"] if r["name"] == slot["name"]]
            project, = [r for r in originals["records"] if r["name"] == slot["name"][4:]]
            expected = {k: parent["files"][k] for k in ("work/Contract.cs", "work/s21/Search.cs", "work/s22/Search.cs")}
            for key in ("Search.csproj", "packages.lock.json"):
                expected["work/project/" + key] = project["files"]["work/" + key]
            if row["arm"] == "Cohesive":
                expected["work/SDK.md"] = parent["files"]["work/SDK.md"]
            else:
                for key in ("Schema.cs", "SchemaChanges.cs"):
                    expected["work/project/" + key] = parent["files"]["work/support/" + key]
            control, = [c for c in controls if c["name"] == f"Run-{slot['arm']}-{slot['trial']}-1"]
            self.assertEqual(control["stages"], [21, 22])
            self.assertEqual({"work/" + k: v for k, v in control["work"].items()}, expected)
            expected["prompt.md"] = prompts.setdefault(row["arm"], row["files"]["prompt.md"])
            self.assertEqual(row["files"], expected)

    def test_replay_outcomes(self):
        """A correct printed key cannot rescue a failed build, process or malformed final line."""
        key = json.dumps(read_layers.oracle())
        self.assertEqual(classify(1, key, "error CS0010"), "build")
        self.assertEqual(classify(1, key, ""), "nonzero")
        self.assertEqual(classify(0, key + "\nunfinished", ""), "format")
        self.assertEqual(classify(0, "hello\n" + key, ""), "exact")
        self.assertEqual(classify(0, json.dumps(dict(read_layers.oracle(), refresh=[])), ""), "different")

    def test_archive(self):
        """Recompute answer scores, file identities and effort summaries independently of logs."""
        data = read_json(HERE / "reviews.json")
        self.assertEqual(data["manifest"], sha(HERE / "manifest.json"))
        manifest = read_json(HERE / "manifest.json")
        self.assertEqual(len(data["runs"]), 16)
        for slot, row in zip(manifest["records"], data["runs"], strict=True):
            for key in ("name", "arm", "block"):
                self.assertEqual(row[key], slot[key])
            source = HERE / "checks" / row["name"]
            self.assertEqual(row["replay"]["files"], lab.files(source))
            self.assertEqual(row["lines"], lines(source))
            self.assertEqual(row["replay"]["nonzero"], len(row["failures"]))
            with patch.object(read_scores, "oracle", read_layers.oracle):
                self.assertEqual(row["grade"], read_scores.score(row["answer"]))
        self.assertEqual(summary(data["runs"]), read_json(HERE / "summary.json"))

    def test_time(self):
        """Measure from the user turn through the first exact successful shell completion."""
        key = json.dumps(read_layers.oracle())
        items = [dict(type="userMessage", startedAtMs=500)]
        for elapsed, command, code in [(100, "cat checks/verify.sh", 0), (200, "sh checks/verify.sh", 1),
                                       (300, "sh /work/checks/verify.sh", 0), (500, "sh checks/verify.sh", 0)]:
            items.append(dict(type="commandExecution", command=command, completedAtMs=500+elapsed,
                              exitCode=code, aggregatedOutput=key))
        events = [dict(method="item/completed", params=dict(item=item)) for item in items]
        self.assertEqual(attempts(events), dict(commandCount=3, nonzero=1, firstExactMs=300))


if __name__ == "__main__":
    unittest.main()
