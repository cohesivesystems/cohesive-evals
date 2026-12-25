"""Check receipt correspondence and the two independent recovery reports without Docker."""
from unittest import TestCase, main

from cohesive_evals.evidence import read_json, sha
import grade
import recovery
from recovery_build import PIN
from test_mixed import measured_inputs

HERE = grade.HERE
EVIDENCE = HERE / "evidence"


class RecoveryTests(TestCase):
    """Keep the recovery claim scoped to observed schedules, inputs and physical owners."""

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
        self.assertEqual(result["verifier"], measured_inputs(recovery.inputs()))
        self.assertEqual(control["verifier"], measured_inputs(grade.qualify.verifier_inputs()))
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
