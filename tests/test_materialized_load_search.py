"""Guard the integrity of the recorded mixed-store qualification without running Docker."""

import hashlib
from importlib import import_module
from pathlib import Path
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha


ROOT = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
defects = import_module("relations.sequence.materialized-view.scorer.defects")


class MaterializedLoadSearchTests(unittest.TestCase):
    """Check the complete verdict matrix and the inputs used by the recorded run."""

    def test_storage_fault_lookup(self):
        """Resolve injected faults using the already validated obligation targets."""
        with patch.object(defects, "targets", side_effect=AssertionError("revalidated targets")):
            self.assertEqual(defects.storage_fault("Cohesive", 4), "truncate-owners")
            self.assertEqual(defects.storage_fault("Cohesive", 5), "advance-cursor")
            self.assertIsNone(defects.storage_fault("Conventional", 4))

    def test_inputs(self):
        """Require requalification when scorer, contract, packages or locks change."""
        report = read_json(ROOT / "qualified.json")["conditions"]
        manifest = ROOT / "sdk/SHA256SUMS"
        self.assertEqual(sha(manifest), report["sdkManifest"])
        for line in manifest.read_text().splitlines():
            digest, name = line.split()
            self.assertEqual(sha(ROOT / "sdk" / name), digest, name)
        inputs = [ROOT / name for name in ("Contract.cs", "LoadSearch.csproj", "qualify.py", "scorer/defects.py",
                                          "scorer/obligations.json")]
        inputs.extend((ROOT / "scorer").glob("*.cs"))
        inputs.extend((ROOT / "locks").glob("*.json"))
        self.assertEqual({str(p.relative_to(ROOT)): sha(p) for p in inputs}, report["inputs"])

    def test_verdicts(self):
        """Require full coverage, clean references and the intended failure in every defect."""
        report = read_json(ROOT / "qualified.json")
        self.assertTrue(report["passed"])
        cases = report["conditions"]["cases"]
        targets = defects.TARGET
        self.assertEqual(len(cases), 4 * len(targets))
        by_name = {case["condition"]: case for case in cases}
        for variant in ("Conventional", "Cohesive"):
            source = (ROOT / "references" / f"{variant}.cs").read_text()
            for stage, target in targets.items():
                ids = {check["id"] for check in defects.CHECKS.values() if check["stage"] <= stage}
                fault = defects.storage_fault(variant, stage)
                for mode in ("reference", "storage-check" if fault else "defect"):
                    name = f"{variant}-{stage}-{mode}"
                    with self.subTest(case=name):
                        result = by_name[name]
                        text = source if mode == "reference" else defects.seed(source, variant, stage)
                        self.assertEqual(result["storageFault"], fault if mode == "storage-check" else None)
                        self.assertEqual(text == source, mode != "defect")
                        self.assertEqual(result["referenceSha256"], hashlib.sha256(text.encode()).hexdigest())
                        self.assertEqual(set(result["checks"]), ids)
                        if mode == "reference":
                            self.assertEqual(result["checks"], dict.fromkeys(ids, "passed"))
                        else:
                            self.assertEqual(result["target"], target["id"])
                            self.assertNotEqual(result["checks"][result["target"]], "passed")


    def test_documented_ids(self):
        """Ensure the public obligation tables agree with the executable catalog by stage."""
        stage = None
        observed = {}
        for line in (ROOT / "README.md").read_text().splitlines():
            if line.startswith("### ") and line[4:5].isdigit():
                stage = int(line.split(".")[0][4:])
            if line.startswith("| MV-"):
                key = line.split("|")[1].strip()
                self.assertNotIn(key, observed)
                observed[key] = stage
        self.assertEqual(observed, {entry["id"]: entry["stage"] for entry in defects.CHECKS.values()})
