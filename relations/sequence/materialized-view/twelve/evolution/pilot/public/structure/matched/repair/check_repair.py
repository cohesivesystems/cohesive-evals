"""Replay schedule, control-source hashes and diagnosis scoring without model access."""
from collections import Counter
from hashlib import sha256
import json
import unittest

from cohesive_evals.evidence import read_json, sha
from repair_study import POLICY, schedule
from symptoms import diagnose
from variants import ARMS, CASES, HERE, original, variant


class RepairChecks(unittest.TestCase):
    """Test matching independently of the session controller."""

    def test_inputs(self):
        """Require all 48 assignments, identical sources and exposed failure pairs."""
        manifest = read_json(HERE/"manifest.json")
        self.assertEqual(manifest["parent"],sha(HERE.parent/"labels/manifest.json"))
        for key,digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/key),digest)
        counts = Counter()
        files = {}
        prompts = {}
        for slot,row in zip(schedule(),manifest["records"],strict=True):
            self.assertTrue(all(row[k] == v for k,v in slot.items()))
            arm, case = row["arm"], row["case"]
            counts[arm,case,row["condition"],row["repeat"]] += 1
            source, lines = variant(HERE.parent,arm,case)
            self.assertEqual(sha(original(HERE.parent,arm)),row["original"])
            self.assertEqual(sha256(source.encode()).hexdigest(),row["files"]["work/Search.cs"])
            self.assertEqual(row["lines"],lines)
            self.assertEqual(files.setdefault((arm,case),row["files"]["work/Search.cs"]),row["files"]["work/Search.cs"])
            prompt = row["files"]["prompt.md"]
            self.assertEqual(prompts.setdefault((arm,row["condition"]),prompt),prompt)
            self.assertEqual(row["baseline"]["failed"],CASES[case])
            if case == "clean":
                self.assertEqual(row["baseline"]["passed"],50)
                self.assertTrue(row["baseline"]["reopened"])
            else:
                self.assertEqual(row["baseline"]["kind"],"behavior")
        expected = Counter((a,c,p,r) for a in ARMS for c in CASES for p in POLICY for r in (1,2))
        self.assertEqual(counts,expected)

    def test_scoring(self):
        """Distinguish wrong locations, extras, malformed answers and clean controls."""
        clean = '{"findings":[]}'
        hit = '{"findings":[{"line":7,"cause":"Previous owner is lost."}]}'
        self.assertTrue(diagnose(clean,{})["exact"])
        self.assertEqual(diagnose(hit,{})["extra"],[7])
        self.assertTrue(diagnose(hit,{"move":7})["exact"])
        self.assertFalse(diagnose(hit,{"move":8})["exact"])
        self.assertEqual(diagnose(clean,{"move":7})["missing"],[7])
        self.assertEqual(diagnose("invalid",{})["status"],"malformed")

    @unittest.skipUnless((HERE/"results/results.json").exists(),"No author archive")
    def test_archive(self):
        """Recompute published localization, source seals and cost totals."""
        archive = read_json(HERE/"results/results.json")
        self.assertEqual(archive["manifest"],sha(HERE/"manifest.json"))
        for row,result in zip(read_json(HERE/"manifest.json")["records"],archive["runs"],strict=True):
            self.assertEqual(row["name"],result["name"])
            self.assertEqual(row["files"]["work/Search.cs"],result["seal"]["initial"])
            self.assertEqual(sha(HERE/"results"/(row["name"]+".cs")),result["source"])
            self.assertEqual(result["charged"],result["review"]["charged"]+result["repair"]["charged"])
            self.assertEqual(result["detection"],diagnose(json.dumps(dict(findings=result["findings"])),row["lines"]))


if __name__ == "__main__":
    unittest.main()
