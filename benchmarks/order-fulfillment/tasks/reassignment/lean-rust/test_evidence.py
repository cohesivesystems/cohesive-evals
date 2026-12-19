"""Check the two-store reassignment evidence without provisioning databases."""
import unittest

from cohesive_evals.evidence import read_json, sha
from qualify_moves import HERE, SDK, cutover, moves, search


class Reassignment(unittest.TestCase):
    """Bind observations to the exact prior deployment, grader and serial moves."""

    def setUp(self):
        """Require a complete successful run."""
        report = read_json(HERE / "report.json")
        self.assertTrue(report["passed"])
        self.data = report["conditions"]

    def test_inputs(self):
        """The old application is identical across the upgrade and initially lacks reviews."""
        prior = read_json(cutover.HERE / "report.json")["conditions"]
        self.assertEqual(self.data["predecessor"], cutover.SDK)
        self.assertEqual(self.data["priorArtifact"], prior["artifact"])
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["entry"], sha(HERE / "Reassignment.lean"))
        self.assertEqual(self.data["grader"], sha(HERE.parent / "verify_moves.py"))
        self.assertEqual(self.data["image"], search.IMAGE)
        self.assertEqual(self.data["previousStatus"], 404)
        for key in ("database", "search"):
            self.assertRegex(self.data["stores"][key], r"^[0-9a-f]{64}$")

    def test_history(self):
        """Reversing and repeating a move yields three identities without rewriting H."""
        result = self.data["observations"]
        self.assertEqual(result["kind"], "passed")
        self.assertEqual(result["restartBoundaries"], 3)
        rows = result["items"]
        self.assertEqual(len({r["id"] for r in rows if isinstance(r["id"], str) and r["id"]}), 3)
        forward = [moves.LINE, moves.OLD, moves.NEW]
        reverse = [moves.LINE, moves.NEW, moves.OLD]
        self.assertEqual([[r["lineId"], r["previousOrderId"], r["orderId"]] for r in rows],
                         [forward, reverse, forward])
        self.assertEqual(result["unrelatedVersion"], self.data["stores"]["versions"]["H"])
        self.assertEqual(self.data["replayBatch"], 69)
        self.assertTrue(self.data["settledAtPause"])

    def test_independent_streams(self):
        """Two GETs retain different image projections without a page publisher."""
        self.assertEqual(self.data["streamEntry"], sha(HERE / "Streams.lean"))
        observed = self.data["independent"]
        self.assertFalse(observed["search"])
        self.assertEqual(len(observed["sites"]), 1)
        self.assertEqual(len(observed["lines"]), 1)
        self.assertEqual(observed["sites"][0], dict(id=observed["sites"][0]["id"], origin="A", destination="B"))
        self.assertEqual(observed["lines"][0], dict(id=observed["lines"][0]["id"], lineId="line",
                                                    previousOrderId="left", orderId="right"))

    def test_publications(self):
        """The failed commit left no prefix and the two equal reservations stayed distinct."""
        events = self.data["independent"]["events"]
        self.assertEqual(events["rollbackStatus"], 503)
        self.assertTrue(events["noPartialPublication"])
        reserved = events["reserved"]
        self.assertEqual(len(reserved), 2)
        self.assertEqual(len({row["id"] for row in reserved}), 2)
        for row in reserved:
            self.assertRegex(row["id"], r"^[1-9][0-9]*$")
            self.assertEqual(row, dict(id=row["id"], type="fulfillment/stock-reserved",
                                       revision=1, payload=dict(sku="sku", quantity=1)))
        depleted = events["depleted"]
        self.assertEqual(len(depleted), 1)
        self.assertRegex(depleted[0]["id"], r"^[1-9][0-9]*$")
        self.assertEqual(depleted[0], dict(id=depleted[0]["id"], type="fulfillment/stock-depleted",
                                           revision=1, payload=dict(sku="sku")))

    def test_page_impact(self):
        """The stock update visits B alone and the pending broad update survives a newer write."""
        self.assertEqual(self.data["impact"], {
            "picking_line": dict(strategy="through", column="order_id", parent="picking_assignment",
                                 key="order_id", page="location"),
            "picking_stock": dict(strategy="direct", column="location"),
            "picking_assignment": dict(strategy="all"),
        })
        versions = self.data["versions"]
        for key in ("A", "B", "H"):
            if key == "B":
                self.assertGreater(versions["direct"][key], versions["before"][key])
            else:
                self.assertEqual(versions["direct"][key], versions["before"][key])
            self.assertGreater(versions["broad"][key], versions["direct"][key])

    def test_commit_failure(self):
        """A deferred rollback retains one pending event while both search pages converge."""
        fault = self.data["fault"]
        self.assertEqual(fault["pendingAfterAbort"], 1)
        self.assertTrue(fault["searchConvergedDuringFault"])
        row = fault["reviewAfterReplay"]
        self.assertTrue(row["id"])
        self.assertEqual(row, dict(id=row["id"], lineId=moves.LINE,
                                   previousOrderId=moves.OLD, orderId=moves.NEW))


if __name__ == "__main__":
    unittest.main()
