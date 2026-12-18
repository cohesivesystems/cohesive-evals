"""Reconcile temporal inputs, grade prefixes and local fault controls without Docker."""
from collections import Counter
from hashlib import sha256
import unittest

from cohesive_evals.evidence import read_json, sha
from label_study import schedule
from temporal import HERE, IDS
from temporal_refs import adapt, starter
from time_faults import FAULTS
from visibility import replace


class TimeChecks(unittest.TestCase):
    """Check every paired packet and reference independently of the run controller."""

    def test_inputs(self):
        """Verify the pinned feed, all 16 assignments and control provenance."""
        manifest = read_json(HERE/"manifest.json")
        parent = HERE.parent/"editions/manifest.json"
        old = read_json(parent)
        self.assertEqual(manifest["previous"], sha(parent))
        for key in ("binary","tokens","seconds","sdk","model","image","feeds"):
            self.assertEqual(manifest[key], old[key])
        for path, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/path), digest)
        counts = Counter()
        packets = {}
        self.assertEqual(len(set(IDS)), 65)
        for slot, row, prior in zip(schedule(), manifest["records"], old["records"], strict=True):
            self.assertTrue(all(row[k] == v for k,v in slot.items()))
            key = row["arm"], row["trial"]
            counts[(*key,row["condition"])] += 1
            self.assertEqual(packets.setdefault(key, row["files"]), row["files"])
            self.assertEqual(sha(starter(HERE.parent,slot)), row["files"]["work/Search.cs"])
            self.assertEqual(row["files"].keys(), prior["files"].keys())
            changed = {k for k,v in row["files"].items() if prior["files"][k] != v}
            self.assertEqual(changed, {"prompt.md","work/Contract.cs","work/SchemaChanges.cs","work/Search.cs"})
            self.assertEqual(row["positive"], dict(kind="passed", passed=65, failed=None, reopened=True))
            self.assertEqual(row["control"], dict(kind="behavior", passed=58, failed="EV-19-1", reopened=None))
            ref = starter(HERE.parent,dict(arm=row["arm"], trial=1))
            self.assertEqual(sha256(adapt(ref.read_text(),row["arm"]).encode()).hexdigest(), row["reference"])
        expected = Counter((a,t,c) for a in ("Cohesive","Conventional") for t in range(1,5)
                           for c in ("build","exercise"))
        self.assertEqual(counts, expected)

    def test_faults(self):
        """Bind each calibration failure to the exact modified source."""
        for fault, outcome in zip(FAULTS, read_json(HERE/"faults.json"), strict=True):
            name, arm, check, before, after = fault
            ref = adapt(starter(HERE.parent, dict(arm=arm,trial=1)).read_text(), arm)
            self.assertEqual(sha256(replace(ref,before,after).encode()).hexdigest(), outcome["source"])
            self.assertEqual((name, arm, check), (outcome["name"], outcome["arm"], outcome["failed"]))


if __name__ == "__main__":
    unittest.main()
