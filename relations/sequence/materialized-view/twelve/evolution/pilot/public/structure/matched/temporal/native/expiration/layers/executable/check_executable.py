"""Reproduce the executable comprehension comparisons without author or database access."""
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from executable import schedule
from lab import HERE, BASE, PARENT, SCHEMA, source
from outcomes import summary
from runpy import run_path
from hashlib import sha256
import read_layers
import read_scores


class ExecutableChecks(unittest.TestCase):
    """Bind offline results to the applications, qualification and identical task content."""

    def test_packets(self):
        """Both conditions must expose the same snapshots, contract and guide under each stack."""
        current = read_json(HERE / "manifest.json")
        parent = read_json(BASE / "manifest.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        for field in ("model", "sdk", "binary", "feeds", "image", "tokens", "seconds"):
            self.assertEqual(current[field], parent[field])
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        self.assertEqual(current["schema"], sha(SCHEMA))
        probe = run_path(str(HERE / "qualify.py"))["probe"]
        controls = read_json(HERE / "checks.json")
        self.assertEqual(len(controls), 8)
        prompts = {}
        for slot, row in zip(schedule(), current["records"], strict=True):
            self.assertEqual(slot, {k: row[k] for k in slot})
            arm, trial = row["arm"], row["trial"]
            c, = [r for r in controls if r["arm"] == arm and r["trial"] == trial]
            self.assertEqual(c["passed"], 56)
            self.assertEqual(c["probe"], sha256(probe().encode()).hexdigest())
            sources = [sha(source(arm, trial, parent)) for parent in (PARENT, BASE)]
            self.assertEqual(c["sources"], sources)
            files = row["files"]
            self.assertEqual([files[f"work/s{s}/Search.cs"] for s in (21, 22)], sources)
            old, = [r for r in parent["records"] if r["name"] == f"{arm}-{trial}-1"]
            for key in ("work/Contract.cs", "work/SDK.md"):
                self.assertEqual(files.get(key), old["files"].get(key))
            self.assertEqual(files["prompt.md"], prompts.setdefault(row["mode"], files["prompt.md"]))
            if row["mode"] == "Run":
                self.assertEqual(files["work/support/Snapshot.cs"], sha(HERE / (arm + ".cs.txt")))
                self.assertEqual(files["work/support/Lab.cs"], sha(HERE / "Lab.cs.txt"))
                self.assertEqual(files["work/Probe.cs"], sha(HERE / "Probe.cs.txt"))
                self.assertEqual(files["work/run.sh"], sha(HERE / "run.sh"))
            else:
                self.assertFalse(any(k.startswith("work/support/") for k in files))
        self.assertEqual(len(set(prompts.values())), 2)

    def test_outcomes(self):
        """Recompute every JSON score and all complete-pair comparisons."""
        study = read_json(HERE / "manifest.json")
        archive = read_json(HERE / "reviews.json")
        self.assertEqual(archive["manifest"], sha(HERE / "manifest.json"))
        self.assertEqual(len({r["name"] for r in archive["runs"]}), 32)
        for slot, row in zip(study["records"], archive["runs"], strict=True):
            self.assertEqual(row["name"], slot["name"])
            self.assertEqual(row["block"], slot["block"])
            self.assertEqual(row["condition"], slot["mode"] + "-" + slot["arm"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["execution"]["full"], row["execution"]["observed"] is not None)
            if slot["mode"] == "Read":
                self.assertEqual(row["execution"]["starts"], 0)
            with patch.object(read_scores, "oracle", read_layers.oracle):
                self.assertEqual(row["grade"], read_scores.score(row["answer"]))
        self.assertEqual(summary(archive["runs"]), read_json(HERE / "summary.json"))


if __name__ == "__main__":
    unittest.main()
