"""Check matched packet identities and compare verified charged costs and preview attempts."""
from collections import Counter
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from rerun import prior, REVISION
from study import ARMS
from summary import describe, verified

HERE = Path(__file__).resolve().parent


def cohort(root):
    """Recompute both checkpoint scopes against the original four pairs."""
    return list(verified(root, prior.schedule, lambda _, slot: prior.base(prior.HERE.parent, slot), 42))


def effort(group):
    """Keep preview command outcomes and opening-cache exposure separate from total effort."""
    runs = [r["review"]["runOutcomes"] for r in group]
    return dict(opening=sum(r["writing"]["openingUncached"] for r in group),
                attempts=Counter(outcome for items in runs for outcome in items),
                verified=sum("success" in items for items in runs),
                retried=sum(len(items)>1 for items in runs))


class SharedChecks(unittest.TestCase):
    """Ensure the new cohort differs only in its declared treatment."""

    def test_pairing(self):
        """Replay the sealed manifest delta without controller or Docker access."""
        manifest = read_json(HERE/"manifest.json")
        self.assertEqual(manifest["sdk"],REVISION)
        self.assertEqual(manifest["previous"],sha(prior.HERE/"manifest.json"))
        old = read_json(prior.HERE/"manifest.json")
        for key in ("image","binary","tokens","seconds","parent","model"):
            self.assertEqual(old[key],manifest[key])
        for before,after in zip(old["records"],manifest["records"],strict=True):
            if before["arm"] == "Cohesive":
                before["files"]["work/SDK.md"] = sha(HERE/"SDK.md")
            self.assertEqual(before,after)

    def test_results(self):
        """Check final and pre-build sources, budgets and verification counters."""
        rows = cohort(HERE)
        self.assertEqual(len(rows),16)
        observations = read_json(HERE/"preview-usage.json")
        self.assertEqual(set(observations),{row["name"] for row in rows})
        for row in rows:
            for key in ("runCommands","runOutcomes","buildCommands"):
                self.assertEqual(observations[row["name"]][key],row["review"][key])
            self.assertFalse(row["writing"]["buildCommands"])
            self.assertEqual(row["writing"]["runCommands"],0)
            self.assertEqual(row["review"]["runCommands"],len(row["review"]["runOutcomes"]))
            self.assertEqual(row["charged"],sum(row[k]["uncached"]+row[k]["output"] for k in ("writing","review")))


if __name__ == "__main__":
    outcome = unittest.main(exit=False)
    if not outcome.result.wasSuccessful():
        raise SystemExit(1)
    for root in (prior.HERE,HERE):
        rows = cohort(root)
        for arm in ARMS:
            group = [row for row in rows if row["arm"] == arm]
            print(root.name,arm,describe(group),effort(group))
        for a,b in zip(rows[::2],rows[1::2],strict=True):
            c,s = (a,b) if a["arm"] == ARMS[0] else (b,a)
            print(c["trial"],c["repeat"],c["charged"],s["charged"],s["charged"]-c["charged"])
