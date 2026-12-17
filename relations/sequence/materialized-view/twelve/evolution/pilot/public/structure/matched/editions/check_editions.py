"""Replay the archived stage 18 pairing, source identities and fault evidence locally."""
from collections import Counter
from hashlib import sha256
import unittest

from cohesive_evals.evidence import read_json, sha
from edition_faults import FAULTS
from editions import HERE, IDS
from label_study import schedule
from references import adapt, starter
from visibility import replace


class EditionChecks(unittest.TestCase):
    """Validate the archive without a model controller or live database."""

    def test_pairing(self):
        """Check the two review conditions differ only after draft sealing."""
        manifest = read_json(HERE/"manifest.json")
        self.assertEqual(manifest["previous"], sha(HERE.parent/"labels/manifest.json"))
        self.assertEqual(manifest["capacity"], sha(HERE.parent/"repair/capacity/manifest.json"))
        for key, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/key), digest)
        cells = Counter()
        pairs = {}
        for slot, row in zip(schedule(), manifest["records"], strict=True):
            self.assertTrue(all(row[k] == v for k, v in slot.items()))
            arm = row["arm"]
            self.assertEqual(sha(starter(HERE.parent, slot)), row["files"]["work/Search.cs"])
            self.assertEqual(row["control"]["failed"], "EV-18-1")
            self.assertEqual(row["control"]["passed"], 51)
            self.assertEqual(row["positive"], dict(kind="passed", passed=58, failed=None, reopened=True))
            ref = adapt(starter(HERE.parent, dict(arm=arm, trial=1)).read_text(), arm)
            self.assertEqual(row["reference"], sha256(ref.encode()).hexdigest())
            pair = arm, row["trial"]
            self.assertEqual(pairs.setdefault(pair, row["files"]), row["files"])
            cells[(*pair, row["condition"])] += 1
        expected = Counter((arm, trial, review) for arm in ("Conventional", "Cohesive")
                           for trial in range(1,5) for review in ("build", "exercise"))
        self.assertEqual(cells, expected)
        self.assertEqual(len(set(IDS)), 58)

    def test_faults(self):
        """Regenerate every partial implementation and verify the intended first failure."""
        for fault, row in zip(FAULTS, read_json(HERE/"faults.json"), strict=True):
            name, arm, check, before, after = fault
            source = adapt(starter(HERE.parent, dict(arm=arm, trial=1)).read_text(), arm)
            self.assertEqual(sha256(replace(source, before, after).encode()).hexdigest(), row["source"])
            self.assertEqual((name, arm, check), (row["name"], row["arm"], row["failed"]))


if __name__ == "__main__":
    unittest.main()
