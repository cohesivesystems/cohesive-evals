"""Verify the page traces, release pins, logical work and actual SQL batching offline."""
import hashlib
import math
import unittest

from cohesive_evals.evidence import read_json, sha
from qualify_batch import BASE, HERE, SDK, comparable, observer
from comparison import related, render, reports


class BatchEvidence(unittest.TestCase):
    """Compare both new sessions to their own independently verified controls."""

    @classmethod
    def setUpClass(cls):
        """Read each timed record once."""
        cls.runs = {mode: reports(mode) for mode in ("indexed", "grouped")}

    def test_qualification(self):
        """Check the builds, change controls, named per-source keys and generation evidence."""
        workers = []
        for mode, (_, report) in self.runs.items():
            reference = read_json(BASE / f"strategies/{mode}-qualification.json")["conditions"]
            debug = read_json(HERE / f"{mode}-qualification.json")
            self.assertTrue(debug["passed"])
            self.assertEqual(debug["postgresImageId"], report["postgresImageId"])
            frame = debug["conditions"]
            for path, digest in frame["inputs"].items():
                self.assertEqual(sha(BASE.parents[4] / path), digest, path)
            self.assertEqual(frame["staged"]["bridge"], hashlib.sha256(observer(mode).encode()).hexdigest())
            for field in ("program", "observer"):
                self.assertEqual(frame["staged"][field], reference["staged"][field])
            for key in ("pages", "supplement"):
                self.assertEqual(comparable(frame[key]), comparable(reference[key]))
            self.assertEqual(frame["cases"], reference["cases"])
            release = report["conditions"]["leanrust"]
            for key in ("staged", "cases", "mongoImageId"):
                self.assertEqual(release[key], frame[key])
            self.assertEqual(frame["build"]["sdk"], SDK)
            self.assertEqual(release["release"]["qualification"], frame["build"])
            self.assertEqual(release["release"]["worker"], sha(BASE / "resident.rs"))
            workers.append(release["release"])
        self.assertEqual(workers[0], workers[1])

    def test_workload(self):
        """Preserve fixtures, controls, setup, arm order, root counts and individual deliveries."""
        for before, after in self.runs.values():
            self.assertTrue(before["passed"] and after["passed"])
            self.assertEqual(before["postgresImageId"], after["postgresImageId"])
            old, new = before["conditions"], after["conditions"]
            for key in ("inputs", "indexes", "columns", "cpu", "mongoImageId", "csharp"):
                self.assertEqual(old[key], new[key], key)
            for path, digest in new["inputs"].items():
                self.assertEqual(sha(BASE.parent / path), digest, path)
            for plan in new["plans"].values():
                for table in ("shipments", "tracking_events", "dispatch_notes"):
                    self.assertEqual(plan["after"][table]["Index Name"], table + "_ordinal")
            self.assertEqual(len(new["runs"]), 102)
            for x, y in zip(old["runs"], new["runs"], strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(x[key], y[key])
                for a, b in zip(x["samples"], y["samples"], strict=True):
                    self.assertEqual((a["mode"], a["roots"]), (b["mode"], b["roots"]))
                    self.assertTrue(math.isfinite(b["ms"]) and b["ms"] > 0)
                    for index, calls, *values in b["sql"]:
                        self.assertTrue(index >= 0 and new["statements"][index] and calls > 0)
                        self.assertTrue(all(math.isfinite(v) and v >= 0 for v in values))

    def test_provider_work(self):
        """Count two SQL batches per full page and compare returned rows on every operation."""
        for before, after in self.runs.values():
            old, new = before["conditions"], after["conditions"]
            for x, y in zip(old["runs"], new["runs"], strict=True):
                if y["arm"] != "leanrust":
                    continue
                for a, b in zip(x["samples"], y["samples"], strict=True):
                    prior = list(related(old, a))
                    current = list(related(new, b))
                    self.assertEqual(sum(c[2] for c in prior), sum(c[2] for c in current))
                    self.assertGreater(len(current), 0)
                    for sql, _, _, _ in current:
                        self.assertIn('"batch"."payload"', sql)
                    if b["mode"] == "rebuild":
                        self.assertEqual(sum(c[1] for c in prior), 16000)
                        self.assertCountEqual([(q.count(" UNION ALL "), n) for q, n, _, _ in current],
                                              [(6, 2000), (0, 2000)])

    def test_tables(self):
        """Keep the published tables reproducible."""
        self.assertEqual(render(), (HERE / "Results.md").read_text())


if __name__ == "__main__":
    unittest.main()
