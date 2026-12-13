"""Check native verification without requiring a Docker daemon."""

import unittest
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from compare_hot import BATCH, PROVIDER, WARM, checked_hosts, report, schedule

HERE = Path(__file__).resolve().parent


class PreparedChecks(unittest.TestCase):
    """Use synthetic counters to test acceptance and rejection independently of timing."""

    def setUp(self):
        """Model one prepared lookup per timed request on a pinned fixture."""
        self.keys = ("small", "wide", "random")
        self.calls = BATCH * sum(
            label == "direct" for label, _ in schedule(PROVIDER, self.keys)
        )
        self.before = {
            "server": "PostgreSQL 17.10 on test",
            "sql": "SELECT id FROM cohesive_reservations",
            "types": "text,text,boolean,boolean",
            "custom": 5,
            "generic": WARM - 5,
        }
        self.after = dict(self.before, generic=self.before["generic"] + self.calls)
        self.data = {
            "engine": "native",
            "hosts": {
                "direct": {
                    "version": "sha256:" + "a" * 64,
                    "before": self.before,
                    "after": self.after,
                }
            },
        }

    def test_custom_and_generic_plans_both_count(self):
        """A prepared statement may receive a mix of custom and generic plans."""
        self.after["custom"] += 1
        self.after["generic"] -= 1
        host = checked_hosts(self.data, self.keys)["direct"]
        self.assertEqual(host["lookup"]["sql"], self.before["sql"])

    def test_counter_drift_and_query_changes_fail(self):
        """Do not accept an unmatched count, changed query or changed parameter types."""
        for field, replacement in (
            ("generic", self.after["generic"] - 1),
            ("custom", 6),
            ("sql", "SELECT 1"),
            ("types", "text"),
        ):
            with self.subTest(field=field):
                self.data["hosts"]["direct"]["after"] = {
                    **self.after,
                    field: replacement,
                }
                with self.assertRaises(ValueError):
                    checked_hosts(self.data, self.keys)

    def test_native_requires_session_evidence(self):
        """A missing snapshot or embedded engine cannot establish native execution."""
        self.before["server"] = self.after["server"] = "PostgreSQL 19.0 (PGlite 0.6.3)"
        with self.assertRaisesRegex(ValueError, "native server"):
            checked_hosts(self.data, self.keys)
        del self.data["hosts"]["direct"]["after"]
        with self.assertRaisesRegex(ValueError, "Missing"):
            checked_hosts(self.data, self.keys)


class ArchivedComparison(unittest.TestCase):
    """Check the saved native run against the independent PGlite protocol capture."""

    def test_native_evidence(self):
        """Verify the exact inputs, prepared lookups and workload recorded for #208."""
        native = HERE / "native"
        validation = HERE / "validation"
        for folder, engine in ((native, "native"), (validation, "pglite")):
            summary = report(folder)
            self.assertEqual(summary["engine"], engine)
            self.assertEqual(summary, read_json(folder / "summary.json"))

        sdk = read_json(native / "sdk.json")
        self.assertEqual(sdk, read_json(validation / "sdk.json"))
        self.assertEqual(sdk["orderingPatchSha256"], sha(HERE / "fusion.patch"))
        self.assertEqual(
            read_json(native / "boundaries/checked.json")["observations"],
            read_json(validation / "boundaries/checked.json")["observations"],
        )

        # The trial verifier already requires stable hosts across all three trials.
        # Pin this archive to the inspected image without constraining fresh runs.
        reference = read_json(validation / "first/prepared.json")["hosts"]
        timed = 0
        for trial in ("first", "second", "third"):
            data = read_json(native / trial / "prepared.json")
            for label, host in data["hosts"].items():
                with self.subTest(trial=trial, reader=label):
                    self.assertEqual(
                        host["version"],
                        "sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193",
                    )
                    captured = reference[label]
                    self.assertEqual(host["seed"], captured["seed"])
                    before = host["before"]
                    self.assertEqual([before["sql"]], captured["initial"]["statements"])
                    self.assertEqual(before["types"], captured["before"]["types"])
                    executions = sum(
                        host["after"][kind] - before[kind] for kind in ("generic", "custom")
                    )
                    self.assertEqual(executions, 10_800)
                    timed += executions
        self.assertEqual(timed, 97_200)


if __name__ == "__main__":
    unittest.main()
