"""Check strategy qualification, matched schedules and physical writes offline."""
import hashlib
import math
import unittest

from cohesive_evals.evidence import read_json, sha
from qualify_routes import BASE, HERE, SDK, POLICIES, observer
from results import REPORTS, publications, render


def schedule(data):
    """Compare every arm in execution order, including affected counts and delivery kinds."""
    return [(r["arm"], r["shape"], r["step"], [(s["mode"], s["roots"]) for s in r["samples"]])
            for r in data["runs"]]


class StrategyTests(unittest.TestCase):
    """Keep strategy changes independent of the twelve-input model and reference verdicts."""

    @classmethod
    def setUpClass(cls):
        """Load the frozen ordered-edge run and both candidate reports once."""
        cls.reports = {mode: read_json(path) for mode, path in REPORTS.items()}

    def test_profiles(self):
        """Tie replay, mutation failures, actual page traces and both builds to the SDK pin."""
        original = read_json(BASE / "report.json")["conditions"]
        releases = []
        artifacts = set()
        for mode in POLICIES:
            debug = read_json(HERE / f"{mode}-qualification.json")
            self.assertTrue(debug["passed"])
            self.assertEqual(debug["postgresImageId"], self.reports[mode]["postgresImageId"])
            frame = debug["conditions"]
            for path, digest in frame["inputs"].items():
                self.assertEqual(sha(BASE.parents[4] / path), digest, path)
            for key in ("cases", "pages", "supplement", "mongoImageId"):
                self.assertEqual(frame[key], original[key], key)
            self.assertEqual(frame["staged"]["bridge"], hashlib.sha256(observer(mode).encode()).hexdigest())
            for key in ("program", "observer"):
                self.assertEqual(frame["staged"][key], original["staged"][key])
            candidate = self.reports[mode]["conditions"]["leanrust"]
            for key in ("staged", "cases", "mongoImageId"):
                self.assertEqual(candidate[key], frame[key])
            self.assertEqual(frame["build"]["sdk"], SDK)
            self.assertEqual(candidate["release"]["qualification"], frame["build"])
            self.assertEqual(candidate["release"]["worker"], sha(BASE / "resident.rs"))
            releases.append(candidate["release"])
            artifacts.add(frame["staged"]["artifact"])
        self.assertEqual(releases[0], releases[1])
        self.assertEqual(len(artifacts), 2)

    def test_schedule(self):
        """Check every measured operation against the prior verified order and budgets."""
        baseline = self.reports["edges"]
        for report in self.reports.values():
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], baseline["postgresImageId"])
            data = report["conditions"]
            for key in ("inputs", "indexes", "columns", "cpu", "mongoImageId", "csharp"):
                self.assertEqual(data[key], baseline["conditions"][key])
            self.assertEqual(schedule(data), schedule(baseline["conditions"]))
            self.assertEqual(len(data["plans"]), 6)
            for plan in data["plans"].values():
                for table in ("shipments", "tracking_events", "dispatch_notes"):
                    self.assertEqual(plan["after"][table]["Index Name"], table + "_ordinal")
            for step in data["runs"]:
                for sample in step["samples"]:
                    self.assertTrue(math.isfinite(sample["ms"]) and sample["ms"] > 0)
                    self.assertTrue(sample["sql"])
                    for index, calls, *cost in sample["sql"]:
                        self.assertTrue(index >= 0 and data["statements"][index] and calls > 0)
                        self.assertTrue(all(math.isfinite(x) and x >= 0 for x in cost))

    def test_physical_strategies(self):
        """Detect silent fallback, incomplete persistence and wrong live reverse routing."""
        for mode, report in self.reports.items():
            data = report["conditions"]
            for shape in ("flat", "skew"):
                builds = list(publications(data, shape))
                self.assertEqual(len(builds), 5)
                for i, writes in enumerate(builds):
                    expected = {"documents": (2000, 100000), "retire": (1, int(i > 0))}
                    if mode == "edges":
                        expected["edges"] = (2000, 800000)
                    if mode == "grouped":
                        expected["grouped"] = (2000, 100000)
                    self.assertEqual({k: v[:2] for k, v in writes.items()}, expected)
            if mode == "edges":
                continue
            reverse = ("SELECT r." if mode == "indexed" else "SELECT root FROM public.cohesive_paged_groups")
            for step in data["runs"]:
                if step["arm"] != "leanrust" or step["step"] < 5:
                    continue
                for sample in step["samples"]:
                    sql = [data["statements"][row[0]] for row in sample["sql"]]
                    self.assertEqual(any(q.startswith(reverse) for q in sql), sample["mode"] != "move")
                    self.assertFalse(any("cohesive_paged_dependencies" in q for q in sql))

    def test_tables(self):
        """Require generated tables to agree with raw values."""
        self.assertEqual(render(), (HERE / "Results.md").read_text())


if __name__ == "__main__":
    unittest.main()
