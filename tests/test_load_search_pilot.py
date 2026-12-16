"""Check the published Load Search pilot without live credentials or provider calls."""
from hashlib import sha256
from importlib import import_module
import unittest
from zipfile import ZipFile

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
        self.check_matrix(RESULTS, 6)

    def test_discovery(self):
        """Pair the eight repeats with their original prompts, runtimes and starting code."""
        self.check_followup(PILOT / "discovery/results")

    def test_package_only(self):
        """Keep the private overlay confined to documentation and archive metadata."""
        root = PILOT / "package-only/results"
        self.check_followup(root)
        self.assertEqual(read_json(root / "results.json")["package"], sha(author.PACKAGE))
        with ZipFile(author.ROOT / "sdk" / author.PACKAGE.name) as original, ZipFile(author.PACKAGE) as overlay:
            guide = "docs/PostgresRootedView.cs"
            self.assertEqual(overlay.read(guide), author.GUIDE.read_bytes())
            self.assertCountEqual(overlay.namelist(), [*original.namelist(), guide])
            changed = {n for n in original.namelist() if original.read(n) != overlay.read(n)}
            self.assertEqual(changed, {"README.md", "lib/net10.0/Cohesive.Adapters.Postgres.xml",
                                       "[Content_Types].xml"})
            for name in changed - {"[Content_Types].xml"}:
                self.assertIn(guide.encode(), overlay.read(name))

    def check_followup(self, root):
        """Check a follow-up against the corresponding six-stage pilot inputs."""
        self.check_matrix(root, 2)
        baseline = read_json(RESULTS / "results.json")
        followup = read_json(root / "results.json")
        self.assertEqual(followup["guide"], sha(author.GUIDE))
        self.assertEqual(followup["baseline"], sha(RESULTS / "results.json"))
        for field in ("models", "images", "execServer"):
            self.assertEqual(followup[field], baseline[field])
        original = {(r["stage"], r["arm"], r["provider"]): r for r in baseline["runs"]}
        for r in followup["runs"]:
            prior = original[r["stage"], r["arm"], r["provider"]]
            for field in ("prompt", "initial"):
                self.assertEqual(r[field], prior[field])
            self.assertEqual(r["inputs"] == prior["inputs"], r["arm"] == "Conventional")

    def check_matrix(self, root, stages):
        """Validate a full two-provider checkpoint matrix and its archived submissions."""
        runs = read_json(root / "results.json")["runs"]
        checks = read_json(author.ROOT / "scorer/obligations.json")
        self.assertEqual(len(runs), stages * 4)
        for stage in range(1, stages + 1):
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
                        source = root / f"{stage}-{r['provider']}-{arm}.cs"
                        self.assertEqual(sha(source), r["source"])
                    else:
                        self.assertEqual(r["source"], r["initial"])
                    if r["kind"] in ("passed", "behavior"):
                        self.assertEqual(set(r["verdicts"]), ids)
                        self.assertEqual(set(r["verdicts"].values()) == {"passed"}, r["kind"] == "passed")
                    else:
                        self.assertIsNone(r["verdicts"])
