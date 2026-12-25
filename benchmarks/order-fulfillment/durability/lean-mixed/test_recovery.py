"""Check receipt correspondence and the two independent recovery reports without Docker."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from cohesive_evals.evidence import read_json, sha
import grade
import recovery
from recovery_build import Fixture, PIN, TRANSPORT

HERE = grade.HERE
EVIDENCE = HERE / "evidence"


class RecoveryTests(TestCase):
    """Keep the recovery claim scoped to observed schedules, inputs and physical owners."""

    def test_projection_uses_only_archived_transport(self):
        """The build must remain self-contained after the pinned archive is extracted."""
        with TemporaryDirectory() as temp:
            source = Path(temp) / "archive"
            output = Path(temp) / "build"
            fixture = Fixture()
            for name in TRANSPORT:
                self.assertTrue(name.startswith(("lean/", "rust/")) or name in fixture.archive_paths)
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
            fixture.project(source, output, "cohesive", Mock())
            for name in TRANSPORT:
                self.assertEqual((output / name).read_text(), name)

    def test_empty_receipts_leave_barrier_armed(self):
        """A successful unrelated write cannot count as a committed reserve."""
        case = recovery.Mixed(Mock(output=Path(".")), Path("."), "empty", Mock())
        case.armed = "after-reserve"
        case.gateway = Mock(return_value=(200, {}))
        reply = case.transport("/write", {"etag": "one", "value": {"receipts": []}})
        self.assertEqual(reply, (200, {}))
        self.assertEqual(case.armed, "after-reserve")
        self.assertIsNone(case.withheld)

    def test_single_journal_snapshot(self):
        """Compare claims with the ordered union of local and remote occurrences."""
        case = recovery.Mixed(Mock(output=Path(".")), Path("."), "journal", Mock())
        case.gateway = Mock()
        case.layout = {}
        stock = dict(root=grade.INVENTORY, key="a", operation="reserve", payload={})
        order = [2, "example/order", "a", "submit", {}]
        row = {"instance": "target"}
        case.observe = Mock(return_value=dict(
            invocation=row, claims=[[1, grade.INVENTORY, "a", "reserve", {}], order], local=[order]))
        receipts = [["other", 1, stock], ["target", 1, stock]]
        with patch.object(grade, "documents", return_value={"local": {"value": {"receipts": receipts}}}):
            self.assertEqual(case.journal(), dict(invocation=row, effects=["reserve", "submit"]))
        case.observe.assert_called_once()

    def test_receipt_correspondence(self):
        """A missing, stale, misrouted or duplicated receipt cannot discharge an intent."""
        command = "fulfillment/reserve"
        payload = {"quantity": 3}
        receipt = dict(root=grade.INVENTORY, key="stock", operation=command, payload=payload)
        first = [2, grade.INVENTORY, "stock", command, payload]
        second = [5, "example/order", "a", "orders/submit", {}]
        claims = [first, second]
        self.assertEqual(recovery.check_claims(claims, [second], [(2, receipt)]),
                         [command, "orders/submit"])
        for local, remote in [
            ([second], []),
            ([first, second], []),
            ([second], [(2, receipt), (2, receipt)]),
            ([second], [(1, receipt)]),
            ([second], [(2, dict(receipt, key="other"))]),
            ([second], [(2, dict(receipt, operation="fulfillment/release"))]),
            ([second], [(2, dict(receipt, payload={"quantity": 4}))]),
        ]:
            with self.subTest(local=local, remote=remote), self.assertRaises(grade.capacity.RequirementFailure):
                recovery.check_claims(claims, local, remote)

    def test_reports(self):
        """Require matching schedule results, production binaries and verified oracle inputs."""
        reference = read_json(grade.BASE / "report.json")["conditions"]
        pg = read_json(EVIDENCE / "postgres.json")
        mixed = read_json(EVIDENCE / "recovery.json")
        self.assertTrue(pg["passed"] and mixed["passed"])
        self.assertEqual(pg["postgresImageId"], mixed["postgresImageId"])
        control, result = pg["conditions"], mixed["conditions"]
        self.assertEqual(result["build"], control["build"])
        self.assertEqual(result["build"]["runtime"], PIN)
        self.assertEqual(result["verifier"], recovery.inputs())
        self.assertEqual(control["verifier"], grade.qualify.verifier_inputs())
        for name in ("recovery_build.py", "mixed_build.py"):
            self.assertEqual(result["build"]["hashes"][name], sha(HERE / name))
        for name in ("barriers.patch", "mutations.patch", "prepare.py"):
            self.assertEqual(result["build"]["hashes"][name], sha(grade.BASE / name))
        self.assertEqual(result["cosmosImage"]["digest"], grade.DIGEST)
        self.assertEqual([case["point"] for case in result["recovery"]], grade.qualify.oracle.POINTS)
        self.assertEqual(result["withheld"], ["after-reserve", "after-release"])
        self.assertEqual(result["drift"], ["foreignInstallation", "unloggedIntents"])
        self.assertEqual(result["ownership"]["inventoryReceipts"], 0)
        self.assertEqual(result["ownership"]["inventory"], 0)
        for key in ("recovery", "capacity", "regression"):
            self.assertEqual(result[key], control[key])
            self.assertEqual(control[key], reference[key])
        self.assertEqual(control["mutations"], reference["mutations"])
        loss = read_json(EVIDENCE / "interruption.json")
        self.assertEqual(result["control"], {k: loss[k] for k in result["control"]})
        self.assertEqual(result["control"]["originalResult"], 404)


if __name__ == "__main__":
    main()
