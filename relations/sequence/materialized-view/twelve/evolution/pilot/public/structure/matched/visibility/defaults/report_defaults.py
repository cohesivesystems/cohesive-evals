"""Verify the published default-sharing cohort and compare it with opt-in sharing."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from default_study import REVISION, prior
from shared.compare import cohort, effort
from study import ARMS
from summary import describe

HERE = Path(__file__).resolve().parent


class DefaultChecks(unittest.TestCase):
    """Keep both treatments matched on prompts, starters, grading and budgets."""

    def test_inputs(self):
        """Check the declared guide and library delta against the opt-in run."""
        manifest = read_json(HERE/"manifest.json")
        previous = read_json(HERE.parent/"shared/manifest.json")
        self.assertEqual(manifest["sdk"], REVISION)
        self.assertEqual(manifest["previous"], sha(prior.HERE/"manifest.json"))
        for key in ("image", "binary", "tokens", "seconds", "model", "parent", "previous"):
            self.assertEqual(previous[key], manifest[key])
        for arm in ARMS:
            before = previous["feeds"][arm]
            after = manifest["feeds"][arm]
            self.assertEqual(before.keys(), after.keys())
            expected = {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"}
            self.assertEqual({k for k in before if before[k] != after[k]},
                             expected if arm == "Cohesive" else set())
        for old, new in zip(previous["records"], manifest["records"], strict=True):
            if old["arm"] == "Cohesive":
                old["files"]["work/SDK.md"] = sha(HERE/"SDK.md")
            self.assertEqual(old, new)

    def test_results(self):
        """Reconcile both checkpoints and verify that builds follow draft sealing."""
        rows = cohort(HERE)
        usage = read_json(HERE/"preview-usage.json")
        self.assertEqual(len(rows), 16)
        self.assertEqual(set(usage), {row["name"] for row in rows})
        for row in rows:
            self.assertFalse(row["writing"]["buildCommands"])
            self.assertEqual(row["writing"]["runCommands"], 0)
            for key in ("runCommands", "runOutcomes", "buildCommands"):
                self.assertEqual(usage[row["name"]][key], row["review"][key])
            self.assertEqual(row["charged"], sum(row[k]["uncached"] + row[k]["output"]
                                                 for k in ("writing", "review")))


if __name__ == "__main__":
    outcome = unittest.main(exit=False)
    if not outcome.result.wasSuccessful():
        raise SystemExit(1)
    for root in (HERE.parent/"shared", HERE):
        rows = cohort(root)
        for arm in ARMS:
            group = [row for row in rows if row["arm"] == arm]
            print(root.name, arm, describe(group), effort(group))
        for a, b in zip(rows[::2], rows[1::2], strict=True):
            c, s = (a, b) if a["arm"] == "Conventional" else (b, a)
            print(c["trial"], c["repeat"], c["charged"], s["charged"], s["charged"] - c["charged"])
