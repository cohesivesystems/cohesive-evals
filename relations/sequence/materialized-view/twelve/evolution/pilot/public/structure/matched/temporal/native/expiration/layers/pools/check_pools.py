"""Verify stage 23 pairing, named controls and the independent prediction rubric offline."""
from collections import Counter
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from pools import BASE, HERE, IDS, starter
from qualify_pools import FAULTS
from read_pools import oracle, score


class PoolChecks(unittest.TestCase):
    """Audit the exact eight parents and repeated review conditions without live services."""

    def test_packets(self):
        """Check both cohorts against stage 22 sources, inherited contracts and budgets."""
        current = read_json(HERE / "manifest.json")
        old = read_json(BASE / "manifest.json")
        reading = read_json(HERE / "reading.json")
        self.assertEqual(current["previous"], sha(BASE / "manifest.json"))
        self.assertEqual(reading["previous"], current["previous"])
        for field in ("model", "tokens", "seconds", "binary", "image"):
            self.assertEqual(current[field], old[field])
        for filename, digest in current["sealed"].items():
            self.assertEqual(sha(HERE / filename), digest)
        self.assertEqual(current["sdk"], (HERE / "sdk.txt").read_text().strip())
        self.assertEqual(current["feeds"]["Conventional"], old["feeds"]["Conventional"])
        self.assertEqual(len(set(IDS)), 90)
        parents = Counter()
        for slot, prior, review in zip(current["records"], old["records"], reading["records"], strict=True):
            self.assertEqual(slot["name"], review["name"])
            self.assertEqual(slot["name"], prior["name"])
            self.assertEqual(slot["condition"], prior["condition"])
            self.assertEqual(slot["starter"], sha(starter(None, slot)))
            self.assertEqual(slot["starter"], slot["files"]["work/Search.cs"])
            self.assertEqual(slot["starter"], review["files"]["work/Search.cs"])
            self.assertEqual(prior["files"]["work/Contract.cs"], review["files"]["work/Contract.cs"])
            self.assertEqual(slot["reference"], sha(HERE / (slot["arm"] + ".cs")))
            self.assertEqual(slot["positive"], dict(kind="passed", passed=90, failed=None, reopened=True))
            self.assertEqual(slot["control"], dict(kind="behavior", passed=84, failed="EV-23-1", reopened=None))
            parents[slot["arm"], slot["trial"], slot["starter"]] += 1
        self.assertEqual(sorted(parents.values()), [2] * 8)

    def test_mutations(self):
        """Recreate each seeded defect against its reference and match its first failure."""
        with patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "FAULTS", FAULTS):
            check_expiry.ExpirationChecks.test_faults(self)

    def test_review(self):
        """Require exact summaries and distinguish refreshed loads from changed aggregates."""
        answer = oracle()
        self.assertEqual(answer, read_json(HERE / "reading.json")["answers"])
        self.assertEqual(score(answer), dict(kind="graded", names=11, pools=11, summaries=5,
                                            owners=10, refresh=10, changed=10))
        self.assertTrue(all(set(c) <= set(r) for c, r in zip(answer["changed"], answer["refresh"], strict=True)))
        self.assertEqual(score(dict(answer, changed=answer["refresh"]))["changed"], 6)
        answer["summaries"][0].reverse()
        self.assertEqual(score(answer)["summaries"], 4)
        answer["summaries"][0][0][1] = True
        self.assertEqual(score(answer)["kind"], "malformed")

    def test_predictions(self):
        """Reconcile every read-only input, response, grade and token charge."""
        from hashlib import sha256
        import review21

        inputs = read_json(HERE / "reading.json")
        results = read_json(HERE / "reviews.json")
        old = read_json(BASE / "manifest.json")
        self.assertEqual(inputs["adapter"], sha(HERE / "read_pools.py"))
        self.assertEqual(inputs["script"], sha(review21.HERE / "review21.py"))
        self.assertEqual(results["manifest"], sha(HERE / "reading.json"))
        prompt = (HERE / "questions.md").read_bytes() + b"\n" + (HERE / "requirement.md").read_bytes()
        for packet, prior, row in zip(inputs["records"], old["records"], results["runs"], strict=True):
            self.assertEqual(row["name"], packet["name"])
            expected = {k: v for k, v in prior["files"].items() if k in ("work/Contract.cs", "work/SDK.md")}
            expected["prompt.md"] = sha256(prompt).hexdigest()
            expected["work/Search.cs"] = sha(starter(None, prior))
            self.assertEqual(packet["files"], expected)
            self.assertEqual(score(row["answer"]), row["grade"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["fileChanges"], 0)

    def test_submissions(self):
        """Use the inherited checkpoint and scope tests against all 90 stage 23 checks."""
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter)):
            check_expiry.ExpirationChecks.test_results(self)
        results = read_json(HERE / "results/results.json")
        self.assertEqual(len(results["runs"]), 16)
        for row in results["runs"]:
            self.assertEqual(row["draft"]["source"], row["seal"]["source"])
            for phase in ("writing", "review"):
                effort = row[phase]
                self.assertEqual(effort["charged"], effort["uncached"] + effort["output"])

    def test_guide_evidence(self):
        """Reconcile the three runtime repairs with source differences and recorded exposure."""
        runs = read_json(HERE / "results/results.json")["runs"]
        group = [row for row in runs if row["arm"] == "Cohesive"]
        for row, trace in zip(group, read_json(HERE / "guide.json"), strict=True):
            self.assertEqual(row["name"], trace["name"])
            failed = row["draft"]["kind"] == "runtime"
            self.assertEqual(trace["mappingErrors"], ["draft"] if failed else [])
            self.assertIn("edit", trace["draft"])
            self.assertEqual("guide" in trace["draft"][:trace["draft"].index("edit")], not failed)
            if failed:
                events = trace["review"]
                self.assertLess(events.index("guide"), events.index("edit"))
                self.assertLess(events.index("build"), events.index("edit"))
                draft = (HERE / "results" / (row["name"] + "-draft.cs")).read_text()
                final = (HERE / "results" / (row["name"] + "-final.cs")).read_text()
                self.assertEqual(draft, final.replace("    [Cohesive.Model.ShapeIgnore]\n", ""))
                self.assertEqual(row["final"]["kind"], "passed")

    def test_totals(self):
        """Rebuild every matched cost comparison and official aggregate from the archive."""
        from pool_results import summarize

        self.assertEqual(read_json(HERE / "summary.json"), summarize())


if __name__ == "__main__":
    unittest.main()
