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

    def test_unchanged_references(self):
        """Preserve the first timeout alongside the isolated repeat on the identical Alchemy tree."""
        folder = HERE / "compensation"
        rechecks = read_json(folder / "subjects/rechecks.json")
        for arm in ("conventional", "alchemy"):
            original = folder / (arm + "-results.json")
            record = rechecks[arm]
            self.assertEqual(record["original"], sha(original))
            self.assertEqual(record["application"], read_json(original)["application"])
            self.assertEqual(record["control"], read_json(original)["control"])
            self.assertEqual(record["attempts"][-1]["kind"], "passed")
        first, repeat = rechecks["alchemy"]["attempts"]
        self.assertEqual(first["kind"], "behavioral")
        self.assertEqual(first["assertion"], "release-unavailable")
        self.assertEqual(first["observed"], [[], []])
        self.assertEqual(sum(repeat["races"].values()), ROUNDS)
