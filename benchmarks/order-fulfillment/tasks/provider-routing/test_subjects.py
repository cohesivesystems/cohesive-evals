"""Keep the mixed-response replay tied to the original compensation contract and result inputs."""

import unittest

from qualify_routing import HERE, NORTH, SOUTH, read_json, sha
from race.verify_race import ROUNDS


class SubjectReplayTests(unittest.TestCase):
    """The SDK revision and binding may change, while the application handoff and checks stay fixed."""

    def test_replay(self):
        """Reconcile source identity, both offline probes and externally observed release counts."""
        folder = HERE / "compensation" / "subjects"
        parent = read_json(folder.parent / "cohesive-results.json")
        report = read_json(folder / "results.json")
        self.assertEqual(report["parent"], parent["application"])
        self.assertNotEqual(report["application"], parent["application"])
        self.assertEqual(report["handoff"], parent["handoff"])
        self.assertEqual(report["offlineProviders"], [NORTH, SOUTH])
        for name, expected in report["inputs"].items():
            self.assertEqual(sha(folder / name), expected, name)
        result = report["result"]
        for key in ("kind", "lostReplies", "kills", "retainedSubmitted", "binarySku"):
            self.assertEqual(result[key], parent["result"][key])
        for key in ("kind", "recovered", "newOrders", "commitments", "retainedReviews"):
            self.assertEqual(result["p1"][key], parent["result"]["p1"][key])
        self.assertEqual(sum(result["races"].values()), ROUNDS)
        self.assertEqual(result["releases"], {NORTH: 1 + result["races"]["reserve"], SOUTH: 1})
