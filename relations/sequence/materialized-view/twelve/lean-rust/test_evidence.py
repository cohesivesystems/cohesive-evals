"""Audit the twelve-input verdicts and database observations without a live SDK."""
import hashlib
import unittest

from cohesive_evals.evidence import read_json
from cohesive_evals.postgres import IMAGE
from run import HERE, ROOT, SDK, bridge, inputs, pilot


class Evidence(unittest.TestCase):
    """Compare the checked-in report with the fixed schedule and source files."""

    @classmethod
    def setUpClass(cls):
        """Load the independent scorer observations once."""
        cls.report = read_json(HERE / "report.json")
        cls.data = cls.report["conditions"]
        cls.pages = cls.data["pages"]
        cls.extra = cls.data["supplement"]

    def test_provenance(self):
        """Bind the recorded decisions to the reviewed toolchain, adapter and fixtures."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.report["postgresImage"], IMAGE)
        self.assertEqual(self.data["mongoImage"], pilot.MONGO)
        self.assertEqual(self.data["inputs"], inputs())
        self.assertEqual(self.data["build"]["sdk"], SDK)
        for key in ("host", "archive", "compiler"):
            self.assertRegex(self.data["build"][key], "^[0-9a-f]{64}$")
        self.assertEqual(self.data["staged"]["bridge"], hashlib.sha256(bridge().encode()).hexdigest())

    def test_controls(self):
        """The original C# reference and mutation verdicts must agree exactly."""
        cases = self.data["cases"]
        self.assertEqual(cases["reference"]["passed"], [
            "page", "collections", "shared", "late", "chain", "reassign", "move",
            "retry", "recovery", "overflow", "rebuild"])
        baseline = read_json(ROOT / "qualified.json")["conditions"]["cases"]
        for mode, failure in [("reference", None), ("drop-type", "chain"), ("drop-move", "move")]:
            self.assertEqual(cases[mode]["failed"], failure)
            for arm in ("conventional", "cohesive"):
                self.assertEqual(cases[mode], baseline[arm + "_" + mode.replace("-", "_")])
        self.assertEqual(cases["supplement"], {"deliveries": 9})

    def test_batches(self):
        """Each of the twelve sources has a distinct expected access pattern."""
        first, scan = self.pages[:2]
        roots = [["A", "B"], ["C", "D"], ["E", "Z"]]
        self.assertEqual(scan["limits"], [2, 2, 2, 2])
        self.assertEqual(scan["stopReads"], 3)
        self.assertEqual(first["roots"], roots)
        self.assertEqual(first["carrierBatches"], {str(i): ["x"] for i in range(3)})
        self.assertEqual(first["sources"], {
            "shipments": roots, "tracking_events": roots, "dispatch_notes": roots,
            "equipment": [["unit"]] * 3, "equipment_types": [["x"]] * 3,
            "customers": [["x"]] * 3, "profiles": [["x"]] * 3, "preferences": [["x"]] * 3,
            "facilities": [["late", "x"], ["x"], ["x"]],
        })

    def test_routing(self):
        """Follow shared, missing, reassigned and detached keys in their own namespaces."""
        for trace, expected in [
            (self.pages, [("facilities", "x", "ABCDE"), ("facilities", "late", "A"),
                          ("equipmentTypes", "x", "ABCDE"), ("profiles", "x", "ABCDE"),
                          ("equipmentTypes", "x", "ACDE"), ("equipmentTypes", "y", "B"),
                          ("preferences", "x", "ABCDE")]),
            (self.extra, [("carriers", "x", "ABCDE"), ("profiles", "x", ""),
                          ("carriers", "x", "ABCDE"), ("customers", "x", "ABCDE"),
                          ("equipment", "unit", "ABCDE"), ("equipmentTypes", "x", "")]),
        ]:
            observed = []
            for i, event in enumerate(trace):
                if "refresh" in event:
                    self.assertEqual(event["commits"], 1)
                    self.assertTrue(all(len(batch) <= 2 for batch in event["refresh"]))
                if "reverse" in event:
                    owners = event["refresh"]
                    self.assertEqual(event["cursors"], [""] + [batch[-1] for batch in owners])
                    self.assertEqual(event["limits"], [2] * (len(owners) + 1))
                    observed.append((trace[i-1]["reverseInput"], *event["reverse"],
                                     "".join(key for batch in owners for key in batch)))
            self.assertEqual(observed, expected)
        self.assertNotIn("profiles", self.extra[2]["sources"])
        self.assertNotIn("preferences", self.extra[8]["sources"])
        self.assertEqual([e["refresh"] for e in self.extra if "refresh" in e and "reverse" not in e],
                         [[["A", "Z"]], [["A"]], [["Z"]]])

    def test_recovery(self):
        """Retain the last committed page and resume after a write fault and overflow."""
        build, = [e for e in self.pages if e.get("outcome") == "build"]
        live, pending = build["generations"]
        self.assertEqual(live["roots"], list("ABCDEZ"))
        self.assertEqual(pending["cursor"], "B")
        self.assertEqual(pending["roots"], ["A", "B"])
        self.assertIn({"overflowCursor": "B"}, self.pages)
        self.assertEqual([e for e in self.pages if "resume" in e],
                         [{"resume": "B", "acquired": [["C", "D"], ["E", "Z"]]}] * 2)
        self.assertEqual(self.pages[-2]["roots"], [["A", "B"], ["C", "E"], ["Z"]])


if __name__ == "__main__":
    unittest.main()
