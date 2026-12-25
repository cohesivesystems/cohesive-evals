"""Replay the matched input delta, sealed applications and aggregate stage 15 costs."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from default_study import REVISION
from shared.compare import cohort, effort
from study import ARMS
from summary import describe

HERE = Path(__file__).resolve().parent
BASE = HERE.parent/"defaults"


class Comparison(unittest.TestCase):
    """Check archived evidence independently of the local session directories."""

    def test_matched(self):
        """Allow only the new revision, local seals, Relations artifacts and guide."""
        old = read_json(BASE/"manifest.json")
        new = read_json(HERE/"manifest.json")
        self.assertEqual(new["sdk"], REVISION)
        for key in ("sdk", "sealed"):
            old[key] = new[key]
        for suffix in ("dll", "xml"):
            name = f"lib/Cohesive.Relations.{suffix}"
            self.assertNotEqual(old["feeds"]["Cohesive"][name], new["feeds"]["Cohesive"][name])
            old["feeds"]["Cohesive"][name] = new["feeds"]["Cohesive"][name]
        for record in old["records"]:
            if record["arm"] == "Cohesive":
                record["files"]["work/SDK.md"] = sha(HERE/"SDK.md")
        self.assertEqual(old, new)

    def test_applications(self):
        """Validate both checkpoints and reconcile session counters with verification events."""
        rows = cohort(HERE)
        usage = read_json(HERE/"preview-usage.json")
        self.assertEqual(len(rows), 16)
        self.assertEqual(set(usage), {row["name"] for row in rows})
        for row in rows:
            self.assertFalse(row["writing"]["buildCommands"])
            self.assertFalse(row["writing"]["runCommands"])
            for key in ("runCommands", "runOutcomes", "buildCommands"):
                self.assertEqual(usage[row["name"]][key], row["review"][key])
            self.assertEqual(row["charged"], sum(row[k]["uncached"] + row[k]["output"]
                                                 for k in ("writing", "review")))


if __name__ == "__main__":
    if not unittest.main(exit=False).result.wasSuccessful():
        raise SystemExit(1)
    for root in (BASE, HERE):
        rows = cohort(root)
        for arm in ARMS:
            group = [row for row in rows if row["arm"] == arm]
            print(root.name, arm, describe(group), effort(group))
        pairs = zip(rows[::2], rows[1::2], strict=True)
        for a, b in pairs:
            c, s = (a, b) if a["arm"] == "Conventional" else (b, a)
            print(c["trial"], c["repeat"], c["charged"], s["charged"], s["charged"] - c["charged"])
