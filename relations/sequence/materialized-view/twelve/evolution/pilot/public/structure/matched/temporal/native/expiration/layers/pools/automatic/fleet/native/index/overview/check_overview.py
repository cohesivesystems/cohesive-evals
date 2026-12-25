"""Reconcile grouped sessions, visibility signals and evidence with the frozen project packets."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import check_expiry
from fleet import IDS
from index_results import ENTRY, HEADING
from overview_results import summarize, visibility
from overview_study import HERE, prior, schedule, starter


class OverviewChecks(unittest.TestCase):
    """Require exact packet identity except for the one declared README addition."""

    def test_inputs(self):
        """Match the schedule to previous input hashes and preserve the scoring configuration."""
        parent = prior.HERE / "manifest.json"
        old = read_json(parent)
        current = read_json(HERE / "manifest.json")
        for folder, data in ((prior.HERE, old), (HERE, current)):
            for path, digest in data["sealed"].items():
                self.assertEqual(sha(folder / path), digest)
        self.assertEqual(current, dict(old, previous=sha(parent), control=current["control"],
                                       sealed=current["sealed"], records=current["records"]))
        parents = {r["name"]: r for r in old["records"]}
        self.assertEqual(len(current["records"]), 24 if current["control"] else 16)
        for slot, row in zip(schedule(current["control"]), current["records"], strict=True):
            key = row["name"].replace("Overview", "Cohesive")
            expected = dict(parents[key]["files"])
            if slot["variant"] == "Overview":
                expected["work/README.md"] = sha(HERE / "project.md")
            self.assertEqual(row, dict(parents[key], **slot, files=expected))
            self.assertEqual(row["starter"], sha(starter(None, row)))

    def test_visibility(self):
        """A listing is not an open and combined output cannot identify which file came first."""
        doc = (HERE / "project.md").read_text()
        project = "<!-- " + HEADING + "\n" + ENTRY
        with TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            for text, source in (("README.md", None), (doc, "overview"), (project, "project"),
                                 (ENTRY, "unknown"), (doc + project, "both")):
                command = dict(type="commandExecution", aggregatedOutput=text)
                path.write_text(json.dumps(dict(method="item/completed", params=dict(item=command))))
                result = visibility(path)
                self.assertEqual(result["firstEntry"], source)
                self.assertEqual(result["overview"], source in ("overview", "both"))
                self.assertEqual(result["filename"], text == "README.md")

    @unittest.skipUnless((HERE / "results/results.json").exists(), "qualification only")
    def test_evidence(self):
        """Reuse the original grade-prefix and budget checks under the matched block schedule."""
        plan = list(schedule(read_json(HERE / "manifest.json")["control"]))
        with (patch.object(check_expiry, "HERE", HERE), patch.object(check_expiry, "IDS", IDS),
              patch.object(check_expiry, "starter", starter),
              patch.object(check_expiry.study, "schedule", lambda: iter(plan))):
            check_expiry.ExpirationChecks.test_results(self)
        rows = read_json(HERE / "results/results.json")["runs"]
        expected = [(r["name"], p, r[p]["source"]) for r in rows for p in ("draft", "final")
                    if r[p]["kind"] == "passed"]
        for key, item in zip(expected, read_json(HERE / "measurements.json"), strict=True):
            self.assertEqual(key, (item["name"], item["phase"], item["source"]))
            self.assertTrue(0 <= item["allocatedBytes"] <= 16 * 1024 * 1024)
        names = [r["name"] for r in rows if r["arm"] == "Cohesive"]
        for name, item in zip(names, read_json(HERE / "adoption.json"), strict=True):
            self.assertEqual(name, item["name"])
            for phase in ("draft", "final"):
                path = HERE / "results" / f"{name}-{phase}.cs"
                self.assertEqual(item[phase]["apiInSource"], "IncrementalGroups" in path.read_text())
        self.assertEqual(summarize(), read_json(HERE / "summary.json"))


if __name__ == "__main__":
    unittest.main()
