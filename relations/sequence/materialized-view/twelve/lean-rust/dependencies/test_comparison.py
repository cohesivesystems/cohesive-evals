"""Audit the #1155 run against frozen qualification, schedule and storage counters."""
import math
import unittest

from cohesive_evals.evidence import read_json, sha
from candidate import SDK
from compare_runs import HERE, render, build_costs


def schedule(data):
    """Keep ordering, delivery kinds and exact affected counts independent of timing noise."""
    return [(r["shape"], r["arm"], r["step"], [(s["mode"], s["roots"]) for s in r["samples"]])
            for r in data["runs"]]


class Comparison(unittest.TestCase):
    """Require equal workloads and distinguish build inserts from incremental reconciliation."""

    @classmethod
    def setUpClass(cls):
        """Read both indexed runs once."""
        cls.before, cls.after = [read_json(d / "performance.json") for d in (HERE.parent, HERE)]
        cls.data = cls.after["conditions"]

    def test_qualification(self):
        """Check the pinned SDK and compare all observations except the toolchain build itself."""
        control = read_json(HERE.parent / "report.json")
        debug = read_json(HERE / "report.json")
        build = debug["conditions"].pop("build")
        control["conditions"].pop("build")
        self.assertTrue(debug["passed"])
        self.assertEqual(debug, control)
        release = self.data["leanrust"]
        self.assertEqual(build["sdk"], SDK)
        self.assertEqual(release["release"]["qualification"], build)
        self.assertEqual(release["release"]["worker"], sha(HERE.parent / "resident.rs"))
        for key in ("staged", "cases", "mongoImageId"):
            self.assertEqual(release[key], debug["conditions"][key])

    def test_workload(self):
        """Require identical sources, database images, indexes, and step-by-step roots."""
        self.assertTrue(self.before["passed"] and self.after["passed"])
        self.assertEqual(self.before["postgresImageId"], self.after["postgresImageId"])
        baseline = self.before["conditions"]
        for key in ("inputs", "csharp", "indexes", "columns", "mongoImageId", "cpu"):
            self.assertEqual(self.data[key], baseline[key], key)
        for path, digest in self.data["inputs"].items():
            self.assertEqual(sha(HERE.parents[1] / path), digest, path)
        self.assertEqual(schedule(self.data), schedule(baseline))
        self.assertEqual(len(self.data["plans"]), 6)
        for plan in self.data["plans"].values():
            for table in ("shipments", "tracking_events", "dispatch_notes"):
                self.assertEqual(plan["after"][table]["Index Name"], table + "_ordinal")

    def test_writes(self):
        """Check both scan paths persist all distinct edges and live refresh still reconciles."""
        for shape in ("flat", "skew"):
            for name, records in build_costs(self.data, shape, True):
                self.assertEqual(len(records), 5)
                for i, counts in enumerate(records):
                    if name == "Retirement":
                        expected = [1, int(i > 0)]
                    else:
                        expected = [2000, 800000 if name == "Dependencies" else 100000]
                    self.assertEqual(counts[:2], expected)
        for step in self.data["runs"]:
            for sample in step["samples"]:
                self.assertTrue(math.isfinite(sample["ms"]) and sample["ms"] > 0)
                queries = []
                for index, calls, *values in sample["sql"]:
                    self.assertTrue(index >= 0 and calls > 0)
                    self.assertTrue(all(math.isfinite(x) and x >= 0 for x in values))
                    queries.append(self.data["statements"][index])
                if step["arm"] == "leanrust":
                    rebuild = sample["mode"] == "rebuild"
                    self.assertEqual(any(q.startswith("WITH wanted AS") for q in queries), not rebuild)
                    inserts = [q for q in queries if q.startswith("INSERT INTO public.cohesive_paged_dependencies")]
                    self.assertEqual(len(inserts), int(rebuild))

    def test_tables(self):
        """Keep the published comparison reproducible from raw evidence."""
        self.assertEqual(render(self.before["conditions"], self.data), (HERE / "Results.md").read_text())


if __name__ == "__main__":
    unittest.main()
