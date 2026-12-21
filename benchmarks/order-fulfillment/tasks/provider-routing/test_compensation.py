"""Test release fixture integrity, independent race outcomes and recorded cold restores."""

import sqlite3
import unittest

from qualify_routing import HERE, NORTH, SOUTH, read_json, sha, v1
from compensation import release_provider as fixture
from compensation import verify_compensation as checks
from compensation.qualify_compensation import PARENTS
from race.verify_race import BLOCKED, ROUNDS, cancelled


class ReleaseTests(unittest.TestCase):
    """Keep identities scoped to one provider, one order and one committed reservation."""

    def test_receipt(self):
        """A wrong pair must fail even on replay, and the committed receipt must be stable."""
        with sqlite3.connect(":memory:") as db:
            fixture.install(db)
            db.execute("INSERT INTO reservations VALUES('key','order','item',2,'hold')")
            receipts = []
            for expected in (201, 200):
                for invalid in (("other", "order", "hold"), ("key", "other", "hold"), ("key", "order", "other")):
                    self.assertEqual((409, None), fixture.release(db, *invalid))
                status, receipt = fixture.release(db, "key", "order", "hold")
                self.assertEqual(expected, status)
                receipts.append(receipt)
                self.assertEqual([(receipt,)], db.execute("SELECT receipt FROM releases").fetchall())
            self.assertEqual(receipts[0], receipts[1])
            self.assertTrue(receipt.startswith("rel-"))

    def test_wrong_effect(self):
        """Reject a missed foreign lookup or a bad POST even with the right final ledger."""
        rows = [["key", "order", "hold", "returned"]]
        expected = [["key", "order", "item", 2, "hold"]]
        calls = [["POST", "key", "order", "hold", 201], ["GET", "key", None, None, 200]]
        self.assertEqual({"key": "returned"}, checks.audit(expected, [rows, calls]))
        for invalid in (["GET", "other", None, None, 404], ["POST", "key", "order", "other", 409]):
            with self.subTest(call=invalid), self.assertRaises(v1.WrongObservation):
                checks.audit(expected, [rows, calls + [invalid]])
        for broken in ([], rows * 2, [["key", "other", "hold", "returned"]]):
            with self.subTest(rows=broken), self.assertRaises(v1.WrongObservation):
                checks.audit(expected, [broken, calls])

    def test_outcomes(self):
        """Only an admitted reservation needs a release, even if a client has yet to receive its reply."""
        accepted = (202, None)
        self.assertEqual("cancel", checks.winner("order", cancelled("order"), (409, None)))
        self.assertEqual("reserve", checks.winner("order", accepted, accepted))
        for left, right in ((cancelled("order"), accepted), (BLOCKED, accepted), (accepted, (409, None)),
                            (cancelled("wrong"), (409, None)), ((500, None), accepted)):
            with self.subTest(left=left, right=right), self.assertRaises(v1.WrongObservation):
                checks.winner("order", left, right)

    def test_evidence(self):
        """Reconcile the two forced releases, optional race winners and every pinned input."""
        for arm, parent in PARENTS.items():
            with self.subTest(arm=arm):
                folder = HERE / "compensation"
                report = read_json(folder / (arm + "-results.json"))
                self.assertEqual((arm, parent), (report["arm"], report["parent"]))
                self.assertNotEqual(parent, report["application"])
                self.assertEqual(report["handoff"], read_json(HERE / "race" / (arm + "-results.json"))["handoff"])
                for name, expected in report["inputs"].items():
                    self.assertEqual(expected, sha(folder / name), name)
                self.assertEqual(dict(kind="detected", status=409, code="OrderNotCancellable"), report["control"])
                result = report["result"]
                self.assertEqual(result["kind"], "passed")
                self.assertEqual(result["p1"]["kind"], "passed")
                self.assertEqual(result["lostReplies"], ["reserve", "release"])
                self.assertEqual(result["kills"], 2)
                self.assertTrue(result["binarySku"] and result["retainedSubmitted"])
                self.assertEqual(sum(result["races"].values()), ROUNDS)
                self.assertEqual(result["releases"], {NORTH: 1 + result["races"]["reserve"], SOUTH: 1})
                for account, count in result["releases"].items():
                    self.assertGreaterEqual(result["releaseAttempts"][account]["POST"], count)

    def test_alchemy_recovery(self):
        """Tie the retained-lease failure and both recovery runs to the historical tree and checks."""
        folder = HERE / "compensation/alchemy-recovery"
        parent = read_json(folder.parent / "alchemy-results.json")
        report = read_json(folder / "results.json")
        self.assertEqual(report["parent"], parent["application"])
        self.assertNotEqual(report["application"], parent["application"])
        self.assertEqual(report["handoff"], parent["handoff"])
        for name, expected in report["inputs"].items():
            self.assertEqual(sha(folder / name), expected, name)
        failure = read_json(folder.parent / "subjects/rechecks.json")["alchemy"]["attempts"][0]
        self.assertEqual(report["control"]["result"], failure)
        for run in ("control", "repair"):
            self.assertGreater(report[run]["storage"]["remainingMs"], 0)
        self.assertTrue(report["control"]["storage"]["releaseInInbox"] or
                        report["control"]["storage"]["releaseInOutbox"])
        for result in (report["repair"]["result"], report["ordinary"]):
            self.assertEqual(result["kind"], "passed")
            self.assertEqual(result["p1"]["kind"], "passed")
            self.assertEqual(result["lostReplies"], ["reserve", "release"])
            self.assertEqual(result["kills"], 2)
            self.assertEqual(sum(result["races"].values()), ROUNDS)
            self.assertEqual(result["releases"], {NORTH: 1 + result["races"]["reserve"], SOUTH: 1})
