"""Pin the approval oracle, parent hashes and inherited check inventory independently of SDK code."""
from pathlib import Path
import unittest
from unittest.mock import Mock

from cohesive_evals.evidence import read_json, sha
from dispatch import ARMS
from prepare import parent
from verify_approval import NEW, SCENARIOS, distinct_commit
from verify_membership import SCENARIOS as INHERITED, WrongObservation, evaluate

HERE = Path(__file__).resolve().parent


class ApprovalTests(unittest.TestCase):
    """Distinguish behavioral failures, missing ordering evidence and fixture errors."""

    def test_ledger_controls(self):
        """Detect duplicates, wrong units, changed history and reuse of a prior key or receipt."""
        old = [["other", "another", "stock", 1, "unrelated"], ["a", "order", "stock", 3, "expired"]]
        fresh = ["b", "order", "stock", 3, "new"]
        self.assertEqual(("b", "new"), distinct_commit(old, old + [fresh], "order", "expired"))
        for index, wrong in enumerate(["other", "another", "other-sku", 4, "expired"]):
            with self.subTest(index=index), self.assertRaises(WrongObservation):
                changed = fresh.copy()
                changed[index] = wrong
                distinct_commit(old, old + [changed], "order", "expired")
        for rows in (old, old[::-1] + [fresh], old + [fresh, fresh]):
            with self.subTest(rows=rows), self.assertRaises(WrongObservation):
                distinct_commit(old, rows, "order", "expired")

    def test_inherited(self):
        """Extend all nine checks without replacing or renaming the existing scenario functions."""
        self.assertEqual(9, len(INHERITED))
        self.assertEqual(5, len(NEW))
        self.assertFalse(INHERITED.keys() & NEW.keys())
        for name, scenario in INHERITED.items():
            self.assertIs(scenario, SCENARIOS[name])

    def test_missing_wait_and_setup_do_not_count_as_behavior(self):
        """Only an observed mismatch can establish a separation-of-duties failure."""
        for error, kind in [(WrongObservation("database-lock-approval", "wait", None), "unsupported"),
                            (WrongObservation("approval.removal-wins", 403, 202), "behavioral"),
                            (OSError("fixture unavailable"), "setup")]:
            with self.subTest(kind=kind):
                result = evaluate(Mock(side_effect=error), "proposer_removed", SCENARIOS)
                self.assertEqual(kind, result["kind"])

    def test_parent_hashes(self):
        """Each frozen source must be its own parent, even where the two native fixtures agree."""
        pins = read_json(HERE / "pins/sources.json")
        self.assertEqual(set(ARMS), set(pins))
        for arm in ARMS:
            self.assertEqual(read_json(parent(arm) / "public.json")["submittedTree"], pins[arm]["tree"])
        self.assertEqual(1, len({row["task"] for row in pins.values()}))
        for field in ("database", "payment", "provider", "search"):
            self.assertEqual(pins["cohesive"][field], pins["cohesive-mcp"][field])

    def test_frozen_submissions(self):
        """Check source provenance, metering and MCP isolation without exposing private transcripts."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                folder = HERE / "results" / arm
                record = read_json(folder / "public.json")
                pins = read_json(HERE / "pins" / f"{arm}.json")
                self.assertEqual(pins["dispatchSha256"][arm], record["hashes"]["dispatch.json"])
                self.assertEqual(sha(folder / "submission.patch"), record["replaySha256"])
                self.assertTrue(record["authorCheckpoint"])
                self.assertEqual(pins.get("exporterSha256"), record.get("exporterSha256"))
                if arm != "cohesive-mcp":
                    self.assertFalse(record["calls"])
                charge = record["growth"] + record["usage"]["outputTokens"]
                self.assertEqual(charge, record["budget"]["charged"])
                self.assertEqual(max(charge - 60_000, 0), record["budget"]["overrun"])

    def test_negative_controls(self):
        """Require both forbidden commitments to have been caught at their named approval checks."""
        controls = read_json(HERE / "controls/results.json")
        for name, assertion in (("authority", "self-approval"), ("proposer_removed", "approval.already-removed")):
            with self.subTest(name=name):
                self.assertEqual(dict(kind="behavioral", assertion=assertion,
                                      expected=[403, None], observed=[202, None]), controls[name])

    def test_cumulative_grades(self):
        """Pin the complete recorded cohort and the observed outcomes on both sides of approval."""
        for arm in ARMS:
            with self.subTest(arm=arm):
                checks = read_json(HERE / "results" / arm / "checks.json")
                results = checks["scenarios"]
                self.assertEqual(set(SCENARIOS), set(results))
                self.assertEqual({"passed"}, {r["kind"] for r in results.values()})
                self.assertEqual({"passed"}, set(checks["authorTests"].values()))
                for name in ("supervisor_removed", "proposer_removed"):
                    self.assertEqual("blocked", results[name]["wait"])
                    self.assertEqual(403, results[name]["denied"])
                recovery = results["approval_recovery"]
                self.assertEqual(4, recovery["approvals"])
                self.assertEqual(1, recovery["commits"])
                self.assertTrue(recovery["recoveredDuringOutage"])
                self.assertEqual(2, results["repeat_incident"]["retainedAudits"])

    def test_replay_evidence(self):
        """Require both SDK replays to preserve the full independent grade and the negative control to fail."""
        replay = HERE / "replay"
        pins = read_json(replay / "sdk.json")
        results = read_json(replay / "checks.json")
        self.assertEqual({"cohesive", "cohesive-mcp"}, set(results))
        for arm, record in results.items():
            with self.subTest(arm=arm):
                frozen = HERE / "results" / arm / "checks.json"
                self.assertEqual(sha(frozen), record["checksSha256"])
                self.assertEqual(pins["trees"][arm], record["tree"])
                self.assertEqual(len(SCENARIOS), record["passed"])
                self.assertEqual(read_json(frozen)["scenarios"]["approval_recovery"], record["approval"])
                suites = ["offline", "membership"]
                if arm == "cohesive":
                    suites.append("supervised")
                self.assertEqual(suites, record["authorSuites"])
        self.assertEqual(read_json(HERE / "controls/results.json")["proposer_removed"],
                         read_json(replay / "missing-grant.json"))
