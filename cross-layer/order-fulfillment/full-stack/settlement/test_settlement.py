"""Exercise provider identity, causality and independently armed outage behavior offline."""
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.extend([str(ROOT / "payment"), str(ROOT / "partner-reservation")])
from processor import SCHEMA, authorize
from audit import REPEAT, RUN, check_upgrade, verify_decisions
from cohesive_evals.evidence import read_json
from settlement_processor import MOVES, record_attempt, transfer


class ProcessorTests(unittest.TestCase):
    """Pin which provider effects are deduplicated, and which errors the app must prevent."""

    def setUp(self):
        """Create the inherited decision without any money movement."""
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA + MOVES)
        _, self.approval, _ = authorize(self.db, "a", "order", 1200, "USD")

    def test_attempts_count_duplicates_independently_of_movements(self):
        """A blocked retry and a deduplicated POST both count without creating money movements."""
        for armed in ("captures", "captures", None):
            record_attempt(self.db, "POST", "captures")
            transfer(self.db, "captures", "same", self.approval, armed)
        self.assertEqual([("POST", "captures")] * 3, self.db.execute("SELECT * FROM attempts").fetchall())
        self.assertEqual((1,), self.db.execute("SELECT count(*) FROM movements").fetchone())

    def test_two_ambiguous_commits(self):
        """Block replay after each commit, then recover the exact receipt using the old key."""
        source = self.approval
        for kind in ("captures", "refunds"):
            code, reference, dropped = transfer(self.db, kind, "one", source, kind)
            self.assertEqual((201, True), (code, dropped))
            self.assertEqual((503, None, False), transfer(self.db, kind, "one", source, kind))
            self.assertEqual((200, reference, False), transfer(self.db, kind, "one", source))
            self.assertEqual((409, None, False), transfer(self.db, kind, "one", "different"))
            source = reference
        self.assertEqual(2, self.db.execute("SELECT count(*) FROM movements").fetchone()[0])

    def test_refunds_require_capture_and_changed_keys_duplicate_effects(self):
        """Reject unrelated sources, while keeping an unsafe retry visible to the grader."""
        self.assertEqual(404, transfer(self.db, "refunds", "one", self.approval)[0])
        self.assertEqual(404, transfer(self.db, "captures", "one", "unknown")[0])
        first = transfer(self.db, "captures", "one", self.approval)
        duplicate = transfer(self.db, "captures", "two", self.approval)
        self.assertEqual((201, 201), (first[0], duplicate[0]))
        self.assertNotEqual(first[1], duplicate[1])

    def test_handoff_rejects_wrong_order_or_receipt(self):
        """Require both handed-off decisions to match their corresponding reservation orders."""
        seed = dict(reservedOrderId="a", declinedOrderId="b")
        decisions = [["x", "a", 1200, "USD", "approved", 0], ["y", "b", 50001, "USD", None, 1]]
        inventory = [["r", "a", "partner-widget", 2, "receipt"], ["s", "b", "partner-widget", 1, "other"]]
        verify_decisions(seed, decisions, inventory)
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions[::-1], inventory)
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions, inventory[::-1])
        decisions[1][4] = "spurious"
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions, inventory)


class DeliveryRepeatTests(unittest.TestCase):
    """Reject task leaks and dependency substitutions in the repeat's starter files."""

    def test_conventional_must_match_exactly(self):
        """Even project changes are out of scope for the conventional starter."""
        path = "src/Fulfillment.Application/Fulfillment.Application.csproj"
        with self.assertRaisesRegex(ValueError, "Conventional starter"):
            check_upgrade("conventional", {path: "old"}, {path: "new"})

    def test_only_the_published_sdk_may_replace_packages(self):
        """Hold the original application and all external package hashes fixed."""
        for arm in ("cohesive", "cohesive-mcp"):
            source = read_json(RUN / arm / "input/checkpoint.json")["source"]
            upgraded = read_json(REPEAT / arm / "dispatch.json")["source"]
            check_upgrade(arm, source, upgraded)
            sdk = next(path for path in upgraded if path.startswith("packages/Cohesive."))
            other = next(path for path in upgraded if path.startswith("packages/Npgsql."))
            for path in (sdk, other, "src/Fulfillment.Application/Program.cs", "hint.md"):
                with self.subTest(arm=arm, path=path):
                    with self.assertRaisesRegex(ValueError, "Unexpected SDK"):
                        check_upgrade(arm, source, {**upgraded, path: "different"})
