"""Protect the approved population, independent policy expectations and sealed run evidence."""

import unittest

from prepare_rollout import PREVIOUS, roster
from qualify_rollout import HERE, SDK, controls, oracle, parent, read_json, sha


class RolloutTests(unittest.TestCase):
    """Check the protocol independently of SDK parsing and candidate database contents."""

    def test_roster(self):
        """The scope is ordered and an outside warehouse shares a provider-local order number."""
        names = ["first", "manual", "live", "expired", "equal", "other"]
        env = roster({name: name for name in reversed(names)})
        self.assertEqual([env[f"WarehouseRoster__{n}__Warehouse"] for n in range(6)], ["north"] * 5 + ["south"])
        self.assertEqual([env[f"WarehouseRoster__{n}__OrderId"] for n in range(6)], names)
        self.assertEqual(oracle.EXTRA["first"][1], oracle.EXTRA["other"][1])
        self.assertNotEqual(oracle.EXTRA["first"][0], oracle.EXTRA["other"][0])

    def test_recompute(self):
        """A source-only change deserves an explanation even when the displayed date is identical."""
        for name in ("first", "live", "manual", "expired", "equal"):
            before = oracle.expected(name, amended=name == "live")
            after = oracle.expected(name, switched=True, amended=name == "live")
            self.assertEqual(after["revision"], before["revision"] + 1)
            self.assertEqual((before["date"]["rule"], after["date"]["rule"]), ("date/v2", "date/v3"))
            self.assertEqual(after["note"], before["note"])
            old, new = before["date"]["winner"], after["date"]["winner"]
            self.assertEqual(old["value"] != new["value"], name in ("first", "live"))
            self.assertEqual(old["source"] != new["source"], name in ("first", "live", "equal"))
        self.assertEqual(oracle.expected("manual", True)["date"]["winner"]["actor"], "operator-a")
        self.assertEqual(oracle.expected("expired", True)["date"]["excluded"],
                         [{"source": "planning", "reason": "expired"}])

    def test_interleaving(self):
        """Keep the source revision distinct from the audit revision and the winning policy."""
        live = [oracle.expected("live"), oracle.expected("live", amended=True), oracle.expected("live", True, True)]
        self.assertEqual([row["revision"] for row in live], [20, 21, 22])
        self.assertEqual([row["date"]["winner"]["revision"] for row in live], [909, 909, 13])
        self.assertEqual(live[1]["date"]["alternatives"][0], live[2]["date"]["winner"])

    def test_evidence(self):
        """Require matching retained records, candidate-independent outcomes and exact mutant kills."""
        expected = {"priority": "partial/first", "all-warehouses": "final/other", "historical": "history/first/3"}
        for arm, store in (("cohesive", "postgres"), ("conventional", "conventional")):
            with self.subTest(arm=arm):
                prior = read_json(PREVIOUS / f"{arm}-results.json")
                result = read_json(HERE / f"{arm}-results.json")
                self.assertEqual((result["arm"], result["kind"]), (arm, "passed"))
                self.assertEqual(result["sdk"], SDK if arm == "cohesive" else None)
                self.assertEqual(result["parent"], sha(PREVIOUS / f"{arm}-results.json"))
                self.assertEqual(result["retained"], dict(freshness=prior["cases"]["reference"], earlier=prior["retained"]))
                self.assertEqual(result["cases"]["reference"], dict(kind="passed", approved=5, other=1, changedDates=2,
                    amendment=13, interruptedAt=2, retriesAfterSuccess=2, restarts=2, legacy=10, providerPages=1))
                self.assertEqual({k: v[-1] for k, v in controls(store).items()}, expected)
                self.assertEqual(set(result["cases"]), set(expected) | {"reference"})
                for name, label in expected.items():
                    parent.validate(name, result["cases"][name], label)
                for name, digest in result["inputs"].items():
                    self.assertEqual(sha(HERE / name), digest, name)
