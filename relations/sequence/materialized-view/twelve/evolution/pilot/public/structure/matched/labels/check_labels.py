"""Check the sealed review contrast locally and report only observed failures."""
from collections import Counter
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from label_study import schedule, starter
from mutations import FAULTS
from qualify_labels import adapt
from study import ARMS
from summary import describe, verified

HERE = Path(__file__).resolve().parent


class LabelChecks(unittest.TestCase):
    """Validate pairing, controls and starter provenance without Docker."""

    def test_pairing(self):
        """Both instructions must follow an identical draft packet per starter."""
        manifest = read_json(HERE/"manifest.json")
        for path, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/path), digest)
        pairs = {}
        cells = Counter()
        for slot, row in zip(schedule(), manifest["records"], strict=True):
            self.assertTrue(all(row[k] == v for k,v in slot.items()))
            self.assertEqual(sha(starter(HERE.parent,slot)),row["files"]["work/Search.cs"])
            self.assertEqual(row["control"]["failed"],"EV-16-1")
            self.assertEqual(row["control"]["passed"],42)
            key = row["arm"], row["trial"]
            self.assertEqual(pairs.setdefault(key,row["files"]),row["files"])
            cells[(*key,row["condition"])] += 1
        self.assertEqual(len(pairs),8)
        for key in pairs:
            for condition in ("build","exercise"):
                self.assertEqual(cells[(*key,condition)],1)

    def test_faults(self):
        """Recreate every seeded defect and bind it to the published control outcome."""
        from hashlib import sha256
        from visibility import replace

        for fault, row in zip(FAULTS, read_json(HERE/"faults.json"), strict=True):
            name, arm, expected, old, new = fault
            path = starter(HERE.parent,dict(arm=arm,trial=1))
            source = adapt(path.read_text(), arm)
            mutant = replace(source,old,new)
            self.assertEqual(sha256(mutant.encode()).hexdigest(),row["source"])
            self.assertEqual((name,arm,expected),(row["name"],row["arm"],row["failed"]))


def report():
    """Separate observed behavioral escapes from blocked or repaired applications."""
    rows = list(verified(HERE,schedule,starter,47))
    for arm in ARMS:
        for condition in ("build","exercise"):
            group = [r for r in rows if r["arm"] == arm and r["condition"] == condition]
            print(arm,condition,describe(group))
            for row in group:
                print(row["name"],[(row[k]["kind"],row[k].get("failed")) for k in ("draft","final")])


if __name__ == "__main__":
    if not unittest.main(exit=False).result.wasSuccessful():
        raise SystemExit(1)
    if (HERE/"results/results.json").exists():
        report()
