"""Check native verification without requiring a Docker daemon."""

import unittest

from compare_hot import BATCH, PROVIDER, WARM, checked_hosts, schedule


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


if __name__ == "__main__":
    unittest.main()
