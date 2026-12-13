"""Check the published Load Search pilot without live credentials or provider calls."""
from hashlib import sha256
from importlib import import_module
import unittest

from cohesive_evals.evidence import read_json, sha

author = import_module("relations.sequence.materialized-view.pilot.author")
PILOT = author.HERE
RESULTS = PILOT / "results"


class PilotEvidenceTests(unittest.TestCase):
    """Check task boundaries, per-stage scope and the frozen source evidence."""

    def test_stages(self):
        """Withhold later application branches and prompts from earlier checkpoints."""
        for stage in range(1, 7):
            contract = author.materialize(author.ROOT / "Contract.cs", stage)
            self.assertEqual("FacilityName" in contract, stage >= 2)
            self.assertEqual("ApplyAsync" in contract, stage >= 3)
            self.assertEqual("Carrier" in contract, stage == 6)
            for arm in author.ARMS:
                task = author.packet(arm, stage)
                self.assertEqual(task.count("\n## "), stage)
                self.assertNotIn("MV-", task)
                self.assertNotIn("#if", author.materialize(author.ROOT / "references" / f"{arm}.cs", stage))

    def test_results(self):
        """Require matched cells, trace arithmetic and complete behavioral verdicts."""
        runs = read_json(RESULTS / "results.json")["runs"]
        checks = read_json(author.ROOT / "scorer/obligations.json")
        self.assertEqual(len(runs), 24)
        for stage in range(1, 7):
            ids = {item["id"] for item in checks.values() if item["stage"] <= stage}
            for arm in author.ARMS:
                pair = [r for r in runs if r["arm"] == arm and r["stage"] == stage]
                self.assertCountEqual([r["provider"] for r in pair], ["gpt", "claude"])
                for key in ("inputs", "initial", "prompt"):
                    self.assertEqual(pair[0][key], pair[1][key])
                start = author.STUB if stage == 1 else author.materialize(
                    author.ROOT / "references" / f"{arm}.cs", stage - 1)
                self.assertEqual(pair[0]["initial"], sha256(start.encode()).hexdigest())
                for r in pair:
                    self.assertEqual(r["charged"], r["uncached"] + r["output"])
                    self.assertEqual(r["stop"] == "token-budget", r["charged"] >= 60_000)
                    if r["added"] or r["removed"]:
                        source = RESULTS / f"{stage}-{r['provider']}-{arm}.cs"
                        self.assertEqual(sha(source), r["source"])
                    else:
                        self.assertEqual(r["source"], r["initial"])
                    if r["kind"] in ("passed", "behavior"):
                        self.assertEqual(set(r["verdicts"]), ids)
                        self.assertEqual(set(r["verdicts"].values()) == {"passed"}, r["kind"] == "passed")
                    else:
                        self.assertIsNone(r["verdicts"])
