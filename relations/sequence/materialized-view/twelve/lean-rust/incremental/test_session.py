"""Audit matched controls, phase records, transaction costs and release qualification."""
import math
import sys
import unittest

from cohesive_evals.evidence import read_json, sha
from benchmark import SDK
from results import BASE, HERE, PHASES, PRIOR, render, samples

sys.path.insert(0, str(PRIOR))
from qualify_batch import comparable
from comparison import related


class SessionEvidence(unittest.TestCase):
    """Compare the resident and per-operation workers for each dependency policy."""

    @classmethod
    def setUpClass(cls):
        """Load the immutable client records once."""
        cls.pairs = {mode: [read_json(path / f"{mode}.json") for path in (PRIOR, HERE)]
                     for mode in ("indexed", "grouped")}

    def test_qualification(self):
        """Keep the exact artifact, change traces, recovery and two fault controls."""
        workers = []
        for mode, (_, after) in self.pairs.items():
            old, new = [read_json(path / f"{mode}-qualification.json") for path in (PRIOR, HERE)]
            self.assertTrue(new["passed"])
            self.assertEqual(new["postgresImageId"], after["postgresImageId"])
            previous, current = old["conditions"], new["conditions"]
            for path, digest in current["inputs"].items():
                self.assertEqual(sha(BASE.parents[4] / path), digest)
            for field in ("program", "observer", "artifact"):
                self.assertEqual(previous["staged"][field], current["staged"][field])
            for field in ("pages", "supplement"):
                self.assertEqual(comparable(previous[field]), comparable(current[field]))
            self.assertEqual(previous["cases"], current["cases"])
            gate = after["conditions"]["leanrust"]
            for field in ("staged", "cases", "mongoImageId"):
                self.assertEqual(gate[field], current[field])
            worker = gate["release"]
            self.assertEqual(worker["qualification"], current["build"])
            self.assertEqual(current["build"]["sdk"], SDK)
            self.assertEqual(worker["worker"], sha(HERE / "resident.rs"))
            workers.append(worker)
        self.assertEqual(workers[0], workers[1])

    def test_matched_clients(self):
        """Check observer pins, control bindings, schedule and every affected count."""
        for before, after in self.pairs.values():
            self.assertTrue(before["passed"] and after["passed"])
            self.assertEqual(before["postgresImageId"], after["postgresImageId"])
            old, new = before["conditions"], after["conditions"]
            for field in ("csharp", "mongoImageId", "cpu", "columns", "indexes"):
                self.assertEqual(old[field], new[field])
            for path, digest in new["inputs"].items():
                self.assertEqual(sha(BASE.parent / path), digest, path)
            for path, digest in old["inputs"].items():
                if path != "lean-rust/resident.rs":
                    self.assertEqual(new["inputs"][path], digest)
            self.assertEqual(len(new["runs"]), 102)
            for a, b in zip(old["runs"], new["runs"], strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(a[key], b[key])
                for x, y in zip(a["samples"], b["samples"], strict=True):
                    self.assertEqual((x["mode"], x["roots"]), (y["mode"], y["roots"]))
                    self.assertTrue(math.isfinite(y["ms"]) and y["ms"] > 0)
                    if b["arm"] == "leanrust":
                        self.assertEqual([(n, r) for _, n, r, _ in sorted(related(old, x))],
                                         [(n, r) for _, n, r, _ in sorted(related(new, y))])

    def test_transactions(self):
        """Require one explicit read-committed transaction per measured incremental call."""
        for _, after in self.pairs.values():
            data = after["conditions"]
            for run in data["runs"]:
                if run["arm"] != "leanrust" or run["step"] < 5:
                    continue
                for op in run["samples"]:
                    statements = {data["statements"][i]: n for i, n, *_ in op["sql"]}
                    self.assertEqual(statements["BEGIN ISOLATION LEVEL READ COMMITTED"], 1)
                    self.assertEqual(statements["COMMIT"], 1)
                    self.assertNotIn("BEGIN", statements)
                    self.assertNotIn("SET TRANSACTION ISOLATION LEVEL READ COMMITTED", statements)

    def test_separate_profiles(self):
        """The instrumented binary must differ, while the fixture, inputs and providers agree."""
        for filename, report in zip(("before.json", "after.json"), self.pairs["indexed"], strict=True):
            profile = read_json(HERE / filename)
            data = report["conditions"]
            build = data["leanrust"]["release"]
            self.assertTrue(profile["verification"]["passed"])
            self.assertEqual(profile["verification"]["postgresImageId"], report["postgresImageId"])
            self.assertEqual(profile["verification"]["conditions"]["mongo"], data["mongoImageId"])
            self.assertEqual(profile["fixture"], data["assemblies"]["leanrust"])
            self.assertEqual(profile["artifact"], data["leanrust"]["staged"]["artifact"])
            self.assertEqual(profile["sdk"], build["qualification"]["sdk"])
            self.assertNotEqual(profile["probe"], build["resident"])
            self.assertEqual(len(profile["movesNs"]), len(samples(data, "flat")))
            for row in profile["movesNs"]:
                self.assertEqual(row.keys(), PHASES.keys())
                self.assertEqual(row["drain"] is None, filename == "after.json")
                self.assertTrue(all(0 <= value <= row["total"] for value in row.values() if value is not None))

    def test_tables(self):
        """Ensure the checked-in tables match the raw numbers."""
        self.assertEqual(render(), (HERE / "Results.md").read_text())


if __name__ == "__main__":
    unittest.main()
