"""Check the recorded inherited-feed proof against its inputs without starting services."""
import unittest
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from qualify_outbox import DEPLOYED, ENTRIES, HERE, SDK, cutover, moves, search


class InheritedOutbox(unittest.TestCase):
    """The same retained feed must support search, review and archive independently."""

    def setUp(self):
        """Require a successful complete live run for each check."""
        report = read_json(HERE / "report.json")
        self.assertTrue(report["passed"])
        self.data = report["conditions"]

    def test_inputs(self):
        """Bind the SDK, unchanged grader, producer SQL, model sources and restore artifact."""
        prior = read_json(cutover.HERE / "report.json")["conditions"]
        self.assertEqual(self.data["build"]["sdk"], SDK)
        self.assertEqual(self.data["predecessor"], cutover.SDK)
        self.assertEqual(self.data["image"], search.IMAGE)
        self.assertEqual(self.data["producer"], sha(DEPLOYED))
        self.assertEqual(self.data["grader"], sha(Path(moves.__file__)))
        self.assertEqual(self.data["models"]["Cutover"], prior["artifact"])
        for entry in ENTRIES:
            self.assertEqual(self.data["entries"][entry.name], sha(entry))
        for key in ("database", "search"):
            self.assertRegex(self.data["stores"][key], r"^[0-9a-f]{64}$")

    def test_standalone(self):
        """The stream reader can recover a prior event with no search infrastructure."""
        self.assertEqual(self.data["standalone"], [
            dict(id="41", lineId=moves.LINE, previousOrderId=moves.OLD, orderId=moves.NEW)])
        self.assertEqual(set(self.data["models"]), {entry.stem for entry in ENTRIES})

    def test_source_identity(self):
        """A reversal and repeated move preserve three unique producer-assigned IDs."""
        result = self.data["observations"]
        self.assertEqual(result["kind"], "passed")
        self.assertEqual(result["restartBoundaries"], 3)
        self.assertEqual(result["unrelatedVersion"], self.data["quietVersion"])
        self.assertEqual(self.data["quietVersion"], self.data["stores"]["versions"]["H"])
        rows = result["items"]
        ids = self.data["archive"]["sourceIds"]
        self.assertEqual([r["id"] for r in rows], ids)
        self.assertEqual(len(set(ids)), 3)
        self.assertGreater(int(ids[0]), int(self.data["existingReceipt"]))
        for row, pair in zip(rows, [(moves.OLD, moves.NEW), (moves.NEW, moves.OLD),
                                    (moves.OLD, moves.NEW)], strict=True):
            self.assertEqual(row, dict(id=row["id"], lineId=moves.LINE,
                                       previousOrderId=pair[0], orderId=pair[1]))

    def test_archive(self):
        """Filtered records and replay across the batch boundary preserve delivered membership."""
        archive = self.data["archive"]
        self.assertGreater(archive["retained"], 64)
        self.assertEqual(archive["replayed"][:-1], self.data["observations"]["items"])
        last = archive["replayed"][-1]
        self.assertGreater(int(last["id"]), int(archive["sourceIds"][-1]))
        self.assertEqual(last, dict(id=last["id"], lineId=moves.LINE,
                                    previousOrderId=moves.NEW, orderId=moves.OLD))

    def test_recovery(self):
        """A deferred failure leaves one unseen move and no search outage."""
        fault = self.data["fault"]
        self.assertEqual(fault["pendingAfterAbort"], 1)
        self.assertTrue(fault["searchConvergedDuringFault"])
        item = fault["reviewAfterReplay"]
        self.assertTrue(item["id"].isdigit())
        self.assertEqual(item, dict(id=item["id"], lineId=moves.LINE,
                                    previousOrderId=moves.OLD, orderId=moves.NEW))


if __name__ == "__main__":
    unittest.main()
