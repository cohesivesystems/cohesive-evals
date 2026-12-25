"""Check the two retained reports against the original workloads and pinned source files."""
import unittest

from build import HERE, SDK
from cohesive_evals.evidence import read_json, sha

SEARCH = HERE.parents[4] / "relations/sequence/lean-rust"
PRIOR = HERE.parents[1] / "remainder/lean-rust/evidence"
CONVENTIONAL = HERE.parent / "evidence/conventional"


class Evidence(unittest.TestCase):
    """Fail on missing observations, mismatched SDKs or stale declarations."""

    @classmethod
    def setUpClass(cls):
        """Load the independently recorded picking and mapping observations."""
        cls.report = read_json(HERE / "report.json")
        cls.results = cls.report["conditions"]
        cls.mapping = read_json(SEARCH / "report.json")

    def test_inputs(self):
        """Bind the same host to both runs and check the source and database digests."""
        self.assertIs(self.report["passed"], True)
        self.assertEqual(self.results["sdk"], SDK)
        for name in ("sdk", "archive", "host"):
            self.assertEqual(self.results[name], self.mapping[name])
        self.assertEqual(self.results["input"], sha(PRIOR / "database.dump"))
        self.assertEqual(self.results["writer"], sha(HERE.parent / "writer.sql"))
        self.assertEqual(self.results["source"], sha(HERE / "Ranked.lean"))
        for field, file in [("source", "Search.lean"), ("bridge", "Bridge.cs"),
                            ("runner", "Runner.cs"), ("arrays", "StopArrays.cs"),
                            ("database", "DatabaseLoadSearch.cs")]:
            self.assertEqual(self.mapping[field], sha(SEARCH / file))

    def test_inherited(self):
        """Match every frozen page, cancellation check, retry order and lifecycle trace."""
        self.assertEqual(self.results["negativeStatus"], 404)
        self.assertEqual(self.results["ranked_page"], read_json(CONVENTIONAL / "session/grade.json"))
        self.assertEqual(self.results["retained"],
                         read_json(CONVENTIONAL / "retained-cancellation.json")["scenarios"])
        self.assertEqual(self.results["lifecycle"], read_json(PRIOR / "report.json")["conditions"]["retained"])
        self.assertEqual(self.results["exclusions"]["checks"], [
            "cancelled-ticket", "shipped-ticket", "stale-ticket-total", "missing-line-must-not-repair-total",
            "corrected-ticket", "unpacked-ticket", "restart-exclusions"])

    def test_placement(self):
        """Keep operations on one snapshot and require explicit independent customer reads."""
        plan = self.mapping["placement"]
        self.assertEqual(plan["target"], dict(id="load/search", revision=4))
        self.assertEqual(plan["sqlite"]["consistency"], "independent")
        self.assertEqual(plan["evaluation"], "local")
        self.assertEqual([(s["domain"], s["inputs"]) for s in plan["statements"]],
                         [("operations", ["loads", "equipment", "stops"]), ("directory", ["customers"])])

    def test_http(self):
        """Pin the grader, derived argument and page contract across both error variants."""
        self.assertEqual(self.mapping["placement"]["textParameters"], ["region"])
        http = self.mapping["http"]
        self.assertEqual(http["grader"], sha(SEARCH.parent / "http_checks.py"))
        self.assertNotEqual(http["revision"], self.mapping["placement"]["revision"])
        self.assertEqual(http["page"], dict(
            path="/loads", offset="offset", pageSize="pageSize", defaultSize=20,
            maxSize=100, maxOffset=2147483647, invalidQuery=dict(status=400, code="invalid-query"),
            missingRelation=dict(status=422, code="missing-required-relation")))
        control = http["control"]
        pages = self.mapping["stages"]["pages"]
        self.assertEqual(control["passed"], pages["passed"])
        self.assertEqual(control["detected"], "LSM-HTTP-005")
        self.assertEqual(len({control["artifact"], control["mutant"], pages["artifact"], pages["mutant"]}), 4)

    def test_dispatch(self):
        """Pin the independent storage grader, same read artifact and exact write projection."""
        stages = self.mapping["stages"]
        edit = stages["dispatch"]
        self.assertEqual(edit["visible"], "passed")
        self.assertEqual(edit["editor"], sha(SEARCH / "DatabaseLoadEditor.cs"))
        self.assertEqual(edit["grader"], sha(
            SEARCH.parents[1] / "oracle/load-search-mapping/src/LoadSearch.Oracle/DispatchNoteChecks.cs"))
        self.assertEqual(edit["readArtifact"], stages["pages"]["artifact"])
        writes = [f"LSM-WRITE-{i:03}" for i in range(1, 6)]
        self.assertEqual(edit["passed"], sorted(stages["pages"]["passed"] + writes))
        self.assertEqual(edit["detected"], writes[:3])
        self.assertNotEqual(edit["artifact"], edit["mutant"])
        plan = edit["plan"]
        self.assertEqual(plan["target"], dict(id="load/dispatch", revision=1))
        self.assertEqual(plan["sqlite"]["domain"], "operations")
        self.assertEqual(plan["sqlite"]["table"], "loads")
        self.assertEqual(plan["columns"], ["id", "lane", "dispatch_note"])
        self.assertEqual(plan["edit"]["key"], "id")
        self.assertEqual(plan["edit"]["nullable"], ["dispatchNote"])
        self.assertEqual(plan["edit"]["columns"], [["lane", "dispatchLane"], ["note", "dispatchNote"]])

    def test_search(self):
        """Each step must retain earlier suites and expose its own well-typed defect."""
        expected = []
        for name, group, count, witness in [("optionalEquipment", "BHV", 6, 2),
                                            ("equipmentType", "TYPE", 5, 1),
                                            ("orderedStops", "STOPS", 5, 2),
                                            ("regional", "REGION", 5, 2),
                                            ("pages", "HTTP", 7, 4)]:
            stage = self.mapping["stages"][name]
            expected.extend(f"LSM-{group}-{i:03}" for i in range(1, count + 1))
            self.assertEqual(stage["visible"], "passed")
            self.assertEqual(stage["passed"], sorted(expected))
            self.assertEqual(stage["detected"], f"LSM-{group}-{witness:03}")
            self.assertNotEqual(stage["mutant"], stage["artifact"])


if __name__ == "__main__":
    unittest.main()
