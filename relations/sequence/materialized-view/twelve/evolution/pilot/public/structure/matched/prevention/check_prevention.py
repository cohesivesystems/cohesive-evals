"""Offline replay of the prevention study's assignments, controls and sealed results."""
from collections import Counter
from hashlib import sha256
import unittest

from cohesive_evals.evidence import read_json, sha
from omissions import variants
from seeds import original
from study import ARMS, plan, starter
from summary import HERE, verified


class PreventionChecks(unittest.TestCase):
    """Distinguish actual author outcomes from separate omission experiments."""

    def test_balance(self):
        """Check paired order and ensure no later submission became a starter."""
        slots = list(plan())
        self.assertEqual(len(slots), 16)
        seen = {}
        for left,right in zip(slots[::2],slots[1::2],strict=True):
            self.assertEqual({left["arm"],right["arm"]},set(ARMS))
            self.assertEqual((left["trial"], left["repeat"]), (right["trial"],right["repeat"]))
            key = left["trial"]
            if key in seen:
                self.assertNotEqual(left["arm"],seen[key])
            seen[key] = left["arm"]
        rows = read_json(HERE/"manifest.json")["records"]
        self.assertEqual(Counter(r["starter"] for r in rows), Counter({
            sha(starter(HERE.parent, slot)):2 for slot in slots}))

    def test_omissions(self):
        """Regenerate every removed policy and verify the observed failure signature."""
        rows = read_json(HERE/"omissions.json")
        self.assertEqual(len({r["name"] for r in rows}),10)
        for row in rows:
            path = original(HERE.parent, row)
            self.assertEqual(sha(path), row["clean"])
            site = row["site"]
            source = dict(variants(path.read_text(), row["trial"], row["arm"]))[site]
            self.assertEqual(sha256(source.encode()).hexdigest(),row["source"])
            if site in ("shared","read"):
                self.assertEqual(row["kind"],"runtime")
                self.assertEqual(row["reason"],"source row limit at EV-12-1")
            else:
                self.assertEqual(row["kind"],"behavior")
                self.assertEqual(row["failed"],"EV-12-3" if site == "owner" else "EV-12-2")
                owners = "A,B" if site == "owner" else "A"
                self.assertEqual(row["reason"],f"affected roots expected [] got [{owners}]")

    def test_archive(self):
        """Enforce the pre-build boundary and identify support failures separately."""
        rows = list(verified())
        self.assertEqual(len(rows),16)
        for row in rows:
            self.assertFalse(row["writing"]["buildCommands"])
            self.assertFalse(row["writing"]["runCommands"])
            self.assertIn(0,row["review"]["buildCommands"])
            for key in ("draft","final"):
                self.assertIn(row[key]["kind"],{"passed","unsupported","behavior","runtime","build","readback"})


if __name__ == "__main__":
    unittest.main()
