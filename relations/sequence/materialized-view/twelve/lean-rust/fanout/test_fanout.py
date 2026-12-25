"""Audit both new fan-out runs against the resident-worker baselines."""
from math import ceil, isfinite
import re
import unittest

from cohesive_evals.evidence import read_json, sha
from fanout import BASE, HERE, SDK, logical, normalize
from report import activity, render, sessions
from comparison import related


def source_work(data, sample):
    """Compare SQL structure, binds, calls and rows across pg_stat_statements spellings."""
    batches = []
    for sql, calls, rows, _ in related(data, sample):
        # A batch uses exactly two real parameters per branch. On some executions
        # PostgreSQL replaces slot ordinals and JSON labels with later placeholders.
        binds = 2 * (sql.count(" UNION ALL ") + 1)
        shape = re.sub(r"\$(\d+)", lambda m: m[0] if int(m[1]) <= binds else "?", sql)
        shape = re.sub(r"SELECT \d+,", "SELECT ?,", shape)
        shape = re.sub(r"E'[A-Za-z]+'", "?", shape)
        batches.append((shape, calls, rows))
    return sorted(batches)


class FanoutEvidence(unittest.TestCase):
    """Require unchanged bounds, workloads, deployments and verifier observations."""

    @classmethod
    def setUpClass(cls):
        """Load each timed session once."""
        cls.sessions = {mode: sessions(mode) for mode in ("grouped", "indexed")}

    def test_qualification(self):
        """Check the original application, oracle, fault controls, key batches and transaction traces."""
        workers = []
        for mode, (_, new) in self.sessions.items():
            old, current = [read_json(root / f"{mode}-qualification.json")
                            for root in (BASE / "incremental", HERE)]
            self.assertTrue(current["passed"])
            self.assertEqual(current["postgresImageId"], new["postgresImageId"])
            previous, frame = old["conditions"], current["conditions"]
            for path, digest in frame["inputs"].items():
                self.assertEqual(sha(BASE.parents[4] / path), digest, path)
            for key in ("artifact", "program", "observer"):
                self.assertEqual(previous["staged"][key], frame["staged"][key])
            self.assertEqual(previous["cases"], frame["cases"])
            for field in ("pages", "supplement"):
                if mode == "indexed":
                    self.assertEqual(normalize(previous[field]), normalize(frame[field]))
                else:
                    self.assertEqual(logical(previous[field]), logical(frame[field]))
                    for event in frame[field]:
                        if "reverse" in event:
                            self.assertEqual(event["cursors"], [])
                            self.assertEqual(event["limits"], [2] * (len(event["refresh"]) + 1))
            release = new["conditions"]["leanrust"]
            for field in ("staged", "cases", "mongoImageId"):
                self.assertEqual(release[field], frame[field])
            self.assertEqual(release["release"]["qualification"], frame["build"])
            self.assertEqual(frame["build"]["sdk"], SDK)
            workers.append(release["release"])
        self.assertEqual(*workers)

    def test_equivalent_work(self):
        """Verify all three arms, execution order, affected roots and related row counts."""
        for before, after in self.sessions.values():
            self.assertTrue(before["passed"] and after["passed"])
            self.assertEqual(before["postgresImageId"], after["postgresImageId"])
            old, new = before["conditions"], after["conditions"]
            for key in ("csharp", "mongoImageId", "cpu", "indexes", "columns", "inputs"):
                self.assertEqual(old[key], new[key], key)
            for path, digest in new["inputs"].items():
                self.assertEqual(sha(BASE.parent / path), digest, path)
            self.assertEqual(new["leanrust"]["release"]["worker"], sha(BASE / "incremental/resident.rs"))
            self.assertEqual(len(new["runs"]), 102)
            for x, y in zip(old["runs"], new["runs"], strict=True):
                for key in ("step", "shape", "arm"):
                    self.assertEqual(x[key], y[key])
                for a, b in zip(x["samples"], y["samples"], strict=True):
                    self.assertEqual((a["mode"], a["roots"]), (b["mode"], b["roots"]))
                    self.assertTrue(isfinite(b["ms"]) and b["ms"] > 0)
                    if y["arm"] == "leanrust":
                        self.assertEqual(source_work(old, a), source_work(new, b))

    def test_refresh_statements(self):
        """Count one transaction, bounded owner reads and one write per populated page."""
        for mode, (_, after) in self.sessions.items():
            data = after["conditions"]
            for run in data["runs"]:
                if run["arm"] != "leanrust" or run["step"] < 5:
                    continue
                for sample in run["samples"]:
                    statements = {data["statements"][i]: n for i, n, *_ in sample["sql"]}
                    self.assertEqual(statements["BEGIN ISOLATION LEVEL READ COMMITTED"], 1)
                    self.assertEqual(statements["COMMIT"], 1)
                    self.assertNotIn("ROLLBACK", statements)
                    reverse = sample["mode"] != "move"
                    pages = ceil(sample["roots"] / 50)
                    metrics = activity(data, sample)
                    self.assertEqual(metrics["writes"], pages)
                    if mode == "indexed":
                        self.assertEqual(metrics["reads"], pages + 1 if reverse else 0)
                        self.assertEqual(metrics["owners"], sample["roots"] if reverse else 0)
                    self.assertEqual(metrics["opens"], int(reverse and mode == "grouped"))

    def test_cursor_traces(self):
        """Match the independent server logs to every verified grouped operation."""
        for label, report in zip(("before", "after"), self.sessions["grouped"], strict=True):
            for shape in ("flat", "skew"):
                trace = read_json(HERE / f"{label}-{shape}.json")
                self.assertTrue(trace["passed"])
                self.assertEqual(trace["postgresImageId"], report["postgresImageId"])
                data, log = report["conditions"], trace["conditions"]
                self.assertEqual(log["shape"], shape)
                self.assertEqual(log["mongo"], data["mongoImageId"])
                self.assertEqual(log["artifact"], data["leanrust"]["staged"]["artifact"])
                self.assertEqual(log["resident"], data["leanrust"]["release"]["resident"])
                self.assertEqual(log["fixture"], data["assemblies"]["leanrust"])
                expected = [s for r in data["runs"] if r["arm"] == "leanrust" and r["shape"] == shape
                            and r["step"] >= 5 for s in r["samples"]]
                for a, b in zip(expected, log["samples"], strict=True):
                    self.assertEqual((a["roots"], a["mode"]), (b["roots"], b["mode"]))
                    reverse = a["mode"] != "move"
                    pages = ceil(a["roots"] / 50)
                    self.assertEqual(len(b["readMs"]), pages + 1 if reverse else 0)
                    self.assertEqual(len(b["openMs"]), int(reverse and label == "after"))
                    self.assertEqual(b["combined"], pages if label == "after" else 0)
                    self.assertTrue(all(isfinite(x) and x >= 0 for x in b["openMs"] + b["readMs"]))

    def test_tables(self):
        """Fail on stale generated tables."""
        self.assertEqual(render(), (HERE / "Results.md").read_text())


if __name__ == "__main__":
    unittest.main()
