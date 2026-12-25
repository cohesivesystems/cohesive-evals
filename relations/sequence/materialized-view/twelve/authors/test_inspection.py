"""Check the paired reader evidence offline, including clean controls and incomplete diagnoses."""
from pathlib import Path
import unittest

from blind.design import LABELS, assertions, diagnose
from blind_grade import observe
from cohesive_evals.evidence import read_json, sha
from inspection_run import ARCHIVE, BLIND, PANEL, schedule

QUALIFIED = Path(__file__).resolve().parents[5] / "cross-layer/order-fulfillment/full-stack/dual-approval/adoption/explain"


class InspectionTests(unittest.TestCase):
    """Verify source provenance, exposure and the independent grader without running a model."""

    def test_cli_pages(self):
        """Reconcile all supplied pages against the six qualified snapshots and original files."""
        cases = read_json(QUALIFIED / "evidence.json")["loadSearch"]
        self.assertEqual(len(cases), 6)
        for case in cases:
            trial, arm = str(case["trial"]), case["arm"]
            self.assertEqual(sha(BLIND / "inputs" / trial / f"{arm}.cs"), case["source"])
            folder = PANEL / "pages" / f"{trial}-{arm}"
            offset = 0
            names = set()
            for size in case["pageBytes"]:
                path = folder / f"{offset}.json"
                names.add(path.name)
                page = read_json(path)
                self.assertEqual(page["snapshotId"], case["snapshot"])
                self.assertEqual(page["freshness"], "declared inputs match")
                self.assertEqual(path.stat().st_size, size)
                if offset == 0:
                    self.assertIn(case["order"], page["facts"])
                offset += len(page["facts"])
                self.assertEqual(page["nextOffset"], None if offset == case["totalFacts"] else offset)
            self.assertEqual(offset, case["totalFacts"])
            self.assertEqual({p.name for p in folder.iterdir()}, names)

    def test_matched_evidence(self):
        """Check participation, unchanged clean files as a metric and independent fault scoring."""
        report = read_json(PANEL / "results.json")
        self.assertEqual(schedule(), report["schedule"])
        plan = [cell for block in schedule() for cell in block]
        cases = {case["input"]["source"]: case for case in ARCHIVE["cases"].values()}
        self.assertEqual(len(report["runs"]), 12)
        for cell, row in zip(plan, report["runs"], strict=True):
            self.assertEqual({key: row[key] for key in cell}, cell)
            self.assertEqual(row["initial"], sha(BLIND / "inputs" / str(row["trial"]) / (row["arm"] + ".cs")))
            self.assertEqual(row["source"], sha(PANEL / row["filename"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            if row["mode"] == "source":
                self.assertFalse(row["extraPages"])
            case = cases[row["initial"]]
            answer = row["answer"] if isinstance(row["answer"], dict) else {}
            actual = observe(case["input"])
            self.assertEqual(row["diagnosis"],
                             diagnose(answer, case["sites"], actual, row["source"] != row["initial"]))
            singles = {label: observe(case["singles"][label]) for label in LABELS}
            self.assertEqual(row["regression"], assertions(answer.get("tests"), observe(case["clean"]),
                                                           actual, observe(row), singles))
