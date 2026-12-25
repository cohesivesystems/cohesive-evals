"""Validate the compact binding replay using the frozen C5 and native Process witnesses."""

import sys
import unittest

from qualify_bindings import CASES, HERE, MANIFEST, REPLAY, c2, prior, read_json, sha
from transfer_checks import WAITING, ledger

sys.path.insert(0, str(HERE / "durable"))
import test_replay


class CompactBindingTests(unittest.TestCase):
    """Require a complete replay without changing the earlier C5 grades."""

    @classmethod
    def setUpClass(cls):
        """Read the sealed inputs and the new evidence without executing either implementation."""
        cls.data = read_json(REPLAY / "results.json")

    def test_lineage(self):
        """Check the chain from the original C5 grade through the previous SDK application."""
        for base in (HERE, HERE / "durable", REPLAY):
            record = read_json(base / "results.json")
            for path, digest in record["inputs"].items():
                self.assertEqual(sha(base / path), digest, path)
        self.assertEqual(self.data["manifest"], MANIFEST)
        self.assertEqual(self.data["version"], "0.1.0-eval." + self.data["sdk"][:8])
        self.assertEqual(set(self.data["references"]), {"cohesive"})
        grade = self.data["references"]["cohesive"]
        previous = read_json(HERE / "durable/results.json")["references"]["cohesive"]
        self.assertEqual(grade["parent"], previous["source"])
        self.assertEqual(grade["kind"], "passed")
        self.assertNotEqual(grade["source"], grade["parent"])
        self.assertEqual(grade["previews"], previous["previews"])

    def test_transfer(self):
        """Reconstruct the retained holds, ticket flow and original provider, including lost replies."""
        test_replay.DurableReactionTests.test_ledger(self)
        test_replay.DurableReactionTests.test_reconciliation(self)

    def test_interrupted_upgrade(self):
        """Check both source hashes, the launch order and every disposition across the upgrade."""
        self.assertEqual(len(self.data["upgrades"]), 2)
        for index, upgrade in enumerate(self.data["upgrades"]):
            with self.subTest(run=index):
                self.check_upgrade(upgrade)

    def check_upgrade(self, upgrade):
        """Reconstruct each transfer with the original independent ledger."""
        grade = self.data["references"]["cohesive"]
        self.assertEqual(upgrade["kind"], "passed")
        for field in ("parent", "source"):
            self.assertEqual(upgrade[field], grade[field])
        held = {name for name, case in CASES.items() if case.hold}
        self.assertEqual(set(upgrade["transfers"]), held)
        roots = read_json(c2.HERE.parent / "results.json")["references"]
        order = roots["cohesive"]["repeat"]["handoff"]["keys"][prior.i8.POST]
        for name, scenario in upgrade["transfers"].items():
            with self.subTest(case=name):
                case = CASES[name]
                self.assertEqual(upgrade["launches"][name], ["old", "new", "new"])
                decision = scenario["decision"]
                rows = scenario["attempts"]
                ledger(case, order, rows, decision["eventId"])
                self.assertEqual(decision["status"], case.terminal)
                self.assertEqual(decision["provider"], case.provider)
                self.assertEqual(scenario["pending"], dict(decision, status=WAITING[case.hold]))
                position = next(i for i, row in enumerate(rows) if row.get("held"))
                key = rows[position]["key"]
                retries = [row for row in rows[position + 1:] if row["key"] == key]
                self.assertTrue(any(row.get("found") for row in retries))
                self.assertTrue(all(row["action"] == "lookup" for row in retries))

    def test_delivery(self):
        """Validate all seven customer timelines using the inherited independent assertions."""
        test_replay.DurableReactionTests.test_notifications(self)


if __name__ == "__main__":
    unittest.main()
