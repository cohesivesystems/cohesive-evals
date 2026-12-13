"""Guard the integrity of the recorded mixed-store qualification without running Docker."""

import hashlib
from importlib import import_module
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha


ROOT = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
seed = import_module("relations.sequence.materialized-view.scorer.defects").seed


class MaterializedLoadSearchTests(unittest.TestCase):
    """Check the complete verdict matrix and the inputs used by the recorded run."""

    def test_inputs(self):
        """Require requalification when scorer, contract, packages or locks change."""
        report = read_json(ROOT / "qualified.json")["conditions"]
        manifest = ROOT / "sdk/SHA256SUMS"
        self.assertEqual(sha(manifest), report["sdkManifest"])
        for line in manifest.read_text().splitlines():
            digest, name = line.split()
            self.assertEqual(sha(ROOT / "sdk" / name), digest, name)
        inputs = [ROOT / name for name in ("Contract.cs", "LoadSearch.csproj", "qualify.py", "scorer/defects.py")]
        inputs.extend((ROOT / "scorer").glob("*.cs"))
        inputs.extend((ROOT / "locks").glob("*.json"))
        self.assertEqual({str(p.relative_to(ROOT)): sha(p) for p in inputs}, report["inputs"])

    def test_verdicts(self):
        """Require full coverage, clean references and the intended failure in every defect."""
        report = read_json(ROOT / "qualified.json")
        self.assertTrue(report["passed"])
        cases = report["conditions"]["cases"]
        self.assertEqual(len(cases), 24)
        by_name = {case["condition"]: case for case in cases}
        for variant in ("Conventional", "Cohesive"):
            source = (ROOT / "references" / f"{variant}.cs").read_text()
            for stage, (count, target) in enumerate([(3, 2), (5, 4), (8, 7), (11, 9), (14, 12), (15, 15)], 1):
                ids = {f"MV-{i:02}" for i in range(1, count + 1)}
                for mode in ("reference", "defect"):
                    name = f"{variant}-{stage}-{mode}"
                    with self.subTest(case=name):
                        result = by_name[name]
                        text = source if mode == "reference" else seed(source, variant, stage)
                        self.assertEqual(result["referenceSha256"], hashlib.sha256(text.encode()).hexdigest())
                        self.assertEqual(set(result["checks"]), ids)
                        if mode == "reference":
                            self.assertEqual(result["checks"], dict.fromkeys(ids, "passed"))
                        else:
                            self.assertEqual(result["target"], f"MV-{target:02}")
                            self.assertNotEqual(result["checks"][result["target"]], "passed")
