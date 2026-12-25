"""Verify the repeated stage 23 controls, inputs and unchanged-draft diagnostic."""
import unittest

from cohesive_evals.evidence import read_json, sha
from automatic_study import BASE, HERE, FAULTS
from replay_getters import sources


class AutomaticChecks(unittest.TestCase):
    """Require the matched experiment to retain the established stage 23 controls."""

    def test_replay(self):
        """Match the three blocked originals and the unattributed reference to exact file hashes."""
        receipts = read_json(HERE / "diagnostic.json")
        prior = read_json(BASE / "manifest.json")["records"][0]
        self.assertEqual(receipts["sdk"], (HERE / "sdk.txt").read_text().strip())
        self.assertEqual(receipts["scorer"], prior["scorer"])
        self.assertEqual(receipts["images"], prior["images"])
        self.assertEqual(len(receipts["rows"]), 4)
        for (name, path), receipt in zip(sources(), receipts["rows"], strict=True):
            self.assertEqual(receipt, dict(name=name, source=sha(path), kind="passed", passed=90,
                                           failed=None, reopened=True))

    def test_inputs(self):
        """Only Cohesive implementation documentation and the two SDK assemblies may differ."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        for path, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / path), digest)
        for field in ("model", "binary", "seconds", "tokens", "image"):
            self.assertEqual(old[field], current[field])
        self.assertEqual(current["sdk"], (HERE / "sdk.txt").read_text().strip())
        self.assertEqual(current["feeds"]["Conventional"], old["feeds"]["Conventional"])
        before = old["feeds"]["Cohesive"]
        after = current["feeds"]["Cohesive"]
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual({k for k in before if before[k] != after[k]},
                         {"lib/Cohesive.dll", "lib/Cohesive.Relations.dll"})
        self.assertEqual(len(current["records"]), 16)
        for row, parent in zip(current["records"], old["records"], strict=True):
            self.assertEqual(row, dict(parent, files=row["files"]))
            self.assertEqual(row["files"].keys(), parent["files"].keys())
            changes = {k for k in row["files"] if row["files"][k] != parent["files"][k]}
            self.assertEqual(changes, {"work/SDK.md"} if row["arm"] == "Cohesive" else set())

    def test_faults(self):
        """Reject changes in the seeded source or first failing obligation."""
        for fault, old, new in zip(FAULTS, read_json(BASE / "faults.json"), read_json(HERE / "faults.json"),
                                   strict=True):
            self.assertEqual((new["name"], new["arm"], new["failed"]), fault[:3])
            self.assertEqual(old["source"], new["source"])


    def test_predictions(self):
        """Recompute each answer and compare the read-only identities to the original manifest."""
        from read_pools import score

        data = read_json(HERE / "reviews.json")
        self.assertEqual(data["manifest"], sha(BASE / "reading.json"))
        slots = read_json(BASE / "reading.json")["records"]
        for slot, row in zip(slots, data["runs"], strict=True):
            self.assertEqual(row["name"], slot["name"])
            self.assertEqual(row["grade"], score(row["answer"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["fileChanges"], 0)

    def test_implementations(self):
        """Reuse the exact previous production diff, grade prefix, budget and receipt checks."""
        from unittest.mock import patch
        import check_pools
        from repeat_results import summary

        with patch.object(check_pools, "HERE", HERE):
            check_pools.PoolChecks.test_submissions(self)
        self.assertEqual(read_json(HERE / "summary.json"), summary())
        rows = read_json(HERE / "results/results.json")["runs"]
        sources = [r for r in rows if r["arm"] == "Cohesive"]
        for trace, row in zip(read_json(HERE / "guide.json"), sources, strict=True):
            self.assertEqual(trace["name"], row["name"])
            for phase in trace["mappingErrors"]:
                self.assertEqual(row[phase]["kind"], "runtime")


if __name__ == "__main__":
    unittest.main()
