"""Offline verification and paired reporting for the divergent visibility archive."""
from hashlib import sha256
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from omissions import variants
from qualify_visibility import base, adapt
from study import ARMS
from summary import verified, describe
from visibility_study import schedule

HERE = Path(__file__).resolve().parent


def rows():
    """Replay the shared checkpoint invariants against this task's grade length."""
    return list(verified(HERE,schedule,base,42))


class VisibilityChecks(unittest.TestCase):
    """Reject drift in starter qualification, negative controls or participant evidence."""

    def test_controls(self):
        """Bind positive adaptations and every negative control to the frozen schedule."""
        manifest = read_json(HERE/"manifest.json")
        for key,digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/key),digest)
        for slot,row in zip(schedule(),manifest["records"],strict=True):
            self.assertEqual(row["control"]["passed"],38)
            self.assertEqual(row["control"]["failed"],"EV-15-1")
            self.assertEqual(row["starter"],sha(base(HERE.parent,slot)))
            source = base(HERE.parent,dict(slot,trial=1)).read_text()
            self.assertEqual(row["reference"],sha256(adapt(source,slot["arm"]).encode()).hexdigest())
        for (slot,source),record in zip(variants(HERE.parent),read_json(HERE/"omissions.json"),strict=True):
            self.assertEqual(record["source"],sha256(source.encode()).hexdigest())
            self.assertEqual(record["name"],slot["name"])
            event = slot["name"] == "event"
            self.assertEqual(record["failed"],"EV-15-3" if event else "EV-15-2")
            self.assertEqual(record["reason"],"affected roots expected [B] got []" if event
                             else "affected roots expected [B,C] got [A,C]")

    def test_archive(self):
        """Check paired identities, phase boundaries, grades and source receipts."""
        runs = rows()
        self.assertEqual(len(runs),16)
        for a,b in zip(runs[::2],runs[1::2],strict=True):
            self.assertEqual({a["arm"],b["arm"]},set(ARMS))
            self.assertEqual((a["trial"],a["repeat"]),(b["trial"],b["repeat"]))
            for row in (a,b):
                self.assertEqual(row["writing"]["buildCommands"],[])
                self.assertEqual(row["writing"]["runCommands"],0)
                for phase in ("draft","final"):
                    self.assertIn(row[phase]["kind"],{"build","runtime","unsupported","readback","behavior","passed"})


if __name__ == "__main__":
    outcome = unittest.main(exit=False)
    if not outcome.result.wasSuccessful():
        raise SystemExit(1)
    runs = rows()
    for arm in ARMS:
        print(arm,describe([r for r in runs if r["arm"] == arm]))
    for a,b in zip(runs[::2],runs[1::2],strict=True):
        c,s = (a,b) if a["arm"] == ARMS[0] else (b,a)
        print(c["trial"],c["repeat"],c["charged"],s["charged"],s["charged"]-c["charged"])
