"""Check both I8 grading records against independent source counts and the preserved I7 grades."""

import unittest

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import files
from qualify_coverage import HERE, NOW, GET, POST, SDK, controls, i7, oracle


class CoverageEvidenceTests(unittest.TestCase):
    """Validate archived results without needing source servers or Docker."""

    def test_seals_and_regressions(self):
        """Pin both applications to the original branch and reject inherited behavioral drift."""
        for arm in ("conventional", "cohesive"):
            with self.subTest(arm=arm):
                report = read_json(HERE / f"{arm}-results.json")
                parent = read_json(i7.HERE / f"{arm}-results.json")
                self.assertEqual(report["kind"], "passed")
                self.assertEqual(report["sdk"], SDK if arm == "cohesive" else parent["sdk"])
                for key, digest in report["inputs"].items():
                    self.assertEqual(sha(HERE / key), digest)
                self.assertEqual(report["binding"], files(HERE / arm))
                self.assertEqual(report["common"], files(HERE / "common") if arm == "conventional" else {})
                for name in ("reference", "rollback"):
                    self.assertEqual(report["retained"][name], parent["results"][name])
                self.assertEqual(report["retained"]["earlier"], parent["retained"])

    def test_reports_and_controls(self):
        """Require each expected display, observed status, and first failing check for each fault."""
        for arm in ("conventional", "cohesive"):
            with self.subTest(arm=arm):
                cases = read_json(HERE / f"{arm}-results.json")["cases"]
                self.assertEqual(cases["live"]["kind"], "passed")
                for index, name in enumerate(("opening", "advance", "gapped", "later", "earlier", "duplicate", "resume")):
                    self.assertEqual(cases["live"]["reports"][name], {
                        GET: oracle.expected(GET, 2 if name == "resume" else 1, NOW),
                        POST: oracle.expected(POST, min(5 + index, 10), NOW),
                    })
                for name in ("offline", "quiet"):
                    self.assertEqual(cases[name], dict(kind="passed", reports={
                        GET: oracle.expected(GET, 1, NOW + 37), POST: oracle.expected(POST, 5, NOW + 37),
                    }))
                self.assertEqual(cases["unknown"], dict(kind="passed", status=503))
                self.assertEqual(cases["new"]["report"], oracle.expected(GET, 0, NOW + 37) | dict(partner="new-partner"))
                parent_store = "postgres" if arm == "cohesive" else "conventional"
                faults = {name: fault[-1] for name, fault in controls(parent_store).items()}
                faults["refetch"] = "quiet/get-trace"
                for name, check in faults.items():
                    grade = cases[name]
                    self.assertEqual((grade["kind"], grade["assertion"]), ("behavioral", check))
                    self.assertNotEqual(grade["observed"], grade["expected"])
