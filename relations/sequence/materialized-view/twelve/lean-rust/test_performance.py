"""Check the recorded three-arm measurements offline against the existing C# fixture."""
import math
import unittest
from collections import Counter
from itertools import permutations

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import IMAGE
from summary import HERE, render

ROOT = HERE.parent

ARMS = ("conventional", "cohesive", "leanrust")


class Performance(unittest.TestCase):
    """Guard against accidental changes to the workload, order or qualified implementations."""

    @classmethod
    def setUpClass(cls):
        """Load the immutable benchmark observations once."""
        cls.report = read_json(HERE / "performance.json")
        cls.data = cls.report["conditions"]
        cls.runs = cls.data["runs"]

    def test_identity(self):
        """The SDK pins, control binding, images and artifact must match their preflights."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.report["postgresImage"], IMAGE)
        # Deliberately avoid importing live runners and their database helpers.
        inputs = self.data["inputs"]
        self.assertTrue({"Scale.cs", "ScaleCycles.cs", "scorer/Schema.cs", "lean-rust/Search.lean",
                         "lean-rust/measure.py", "lean-rust/Resident.cs", "lean-rust/resident.rs",
                         "lean-rust/report.json"}.issubset(inputs))
        for path, digest in inputs.items():
            self.assertEqual(sha(ROOT / path), digest, path)
        previous = read_json(ROOT / "current-overlap.json")["conditions"]
        control = self.data["csharp"]
        self.assertEqual(control["revision"], previous["revision"])
        self.assertTrue(control["overlap"])
        self.assertEqual(control["sources"]["Conventional"], previous["conventional"])
        self.assertEqual(control["sources"]["Cohesive"], sha(ROOT / "references/current/Cohesive.cs"))
        self.assertEqual(control["cases"], previous["cases"])
        reference = read_json(HERE / "report.json")["conditions"]
        arm = self.data["leanrust"]
        self.assertEqual(arm["cases"], reference["cases"])
        self.assertEqual(arm["staged"], reference["staged"])
        self.assertEqual(arm["release"]["worker"], sha(HERE / "resident.rs"))
        for key in ("sdk", "archive"):
            self.assertEqual(arm["release"]["qualification"][key], reference["build"][key])
        for report in (control, arm):
            self.assertEqual(report["mongoImageId"], self.data["mongoImageId"])

    def test_schedule(self):
        """Verify all 30 builds, 504 changes and the balance of both 12-cycle series."""
        self.assertEqual(len(self.runs), 102)
        for shape, counts in [("flat", [1, 199, 201, 1, 200, 200, 200]),
                              ("skew", [1, 99, 143, 1, 100, 142, 4451])]:
            series = [r for r in self.runs if r["shape"] == shape]
            self.assertEqual([r["step"] for r in series], [step for step in range(17) for _ in ARMS])
            orders = []
            for i in range(0, len(series), 3):
                order = tuple(r["arm"] for r in series[i:i+3])
                self.assertCountEqual(order, ARMS)
                orders.append(order)
            self.assertEqual(Counter(orders[5:]), Counter({p: 2 for p in permutations(ARMS)}))
            for r in series:
                modes = ["move", "vacated", "joined", "move", "restored", "middle", "busy"]
                rebuild = r["step"] < 5
                self.assertEqual([s["mode"] for s in r["samples"]], ["rebuild"] if rebuild else modes)
                self.assertEqual([s["roots"] for s in r["samples"]], [100000] if rebuild else counts)

    def test_stock(self):
        """Link the longer first-build replay to this exact indexed record and its binaries."""
        stock = read_json(HERE / "stock.json")
        self.assertTrue(stock["passed"])
        self.assertEqual(stock["postgresImageId"], self.report["postgresImageId"])
        frame = stock["conditions"]
        self.assertEqual(frame["runner"], sha(HERE / "stock.py"))
        self.assertEqual(frame["indexed"], sha(HERE / "performance.json"))
        self.assertEqual(frame["mongoImageId"], self.data["mongoImageId"])
        self.assertCountEqual(frame["samples"], ARMS)
        for sample in frame["samples"].values():
            self.assertEqual((sample["mode"], sample["roots"]), ("rebuild", 100000))
            self.assertGreater(sample["ms"], 0)
            self.assertTrue(sample["costs"])
        self.assertEqual((HERE / "Results.md").read_text(), render(self.data, frame))

    def test_plans(self):
        """Verify the prepared 50-key ordinal probes on both sides of the physical change."""
        plans = self.data["plans"]
        self.assertEqual(set(plans), {s + a for s in ("flat", "skew") for a in ARMS})
        for plan in plans.values():
            self.assertEqual(plan["collation"], "en_US.utf8")
            for table in ("shipments", "tracking_events", "dispatch_notes"):
                before = plan["before"][table]
                if before["Node Type"] == "Gather":
                    before, = before["Plans"]
                self.assertEqual((before["Node Type"], before["Relation Name"]), ("Seq Scan", table))
                after = plan["after"][table]
                self.assertEqual((after["Node Type"], after["Index Name"]), ("Index Scan", table + "_ordinal"))

    def test_measurements(self):
        """Require finite client durations and valid PostgreSQL counters on each observation."""
        self.assertEqual(self.data["columns"], ["statement", "calls", "rows", "planMs", "execMs", "walBytes"])
        for step in self.runs:
            for sample in step["samples"]:
                self.assertGreater(sample["ms"], 0)
                self.assertTrue(math.isfinite(sample["ms"]))
                self.assertTrue(sample["sql"])
                for index, calls, rows, planning, elapsed, wal in sample["sql"]:
                    self.assertGreaterEqual(index, 0)
                    self.assertTrue(self.data["statements"][index])
                    self.assertGreater(calls, 0)
                    self.assertTrue(all(math.isfinite(v) and v >= 0 for v in (rows, planning, elapsed, wal)))


if __name__ == "__main__":
    unittest.main()
