"""Hand-calculated checkpoints for the independent evaluator and fixed schedules."""

import unittest

from histories import cases, number, RESTART
from oracle import Oracle


class Histories(unittest.TestCase):
    """Verify expected decisions without running or inspecting reference applications."""

    def play(self, name, index=0):
        """Return all command outcomes and the independently reconstructed final snapshot."""
        model = Oracle()
        steps = [steps for label, steps in cases(True) if label == name][index]
        replies = [model.apply(step) for step in number(steps) if step != RESTART]
        return [r.get("revision", r["result"]) for r in replies], model.observe()

    def test_receipt_then_replay(self):
        """The old revision survives later receipts and only distinct IDs consume units."""
        replies, state = self.play("interaction.retry")
        self.assertEqual([1, 2, 3, 4, 4, "Conflict", 5, 4], replies)
        self.assertEqual(2, state["loads"][0]["remaining"])
        self.assertEqual([0, 0, 0, 4, 4], [event["units"] for event in state["history"]])

    def test_reservation(self):
        """The final receipt cannot free another load's overlapping booking on retry."""
        replies, state = self.play("interaction.release")
        self.assertEqual([1, 2, 3, 4, 5, 1, 1, 2, "Rejected", 5, "Rejected"], replies)
        self.assertEqual(["Delivered", "Assigned", "Open"], [r["status"] for r in state["search"]])

    def test_quantity(self):
        """Legacy completion delivers just the outstanding units."""
        replies, state = self.play("interaction.remainder")
        self.assertEqual([1, 2, 3, 4, "Rejected", 5], replies)
        self.assertEqual(6, state["history"][-1]["units"])
        self.assertEqual(0, state["loads"][0]["remaining"])

    def test_identity(self):
        """Invalid-argument and unknown-load decisions survive changes to eligibility."""
        self.assertEqual(["Rejected", "Conflict", "Rejected", 1], self.play("command.identity", 3)[0])
        self.assertEqual(["Rejected", 1, 2, "Rejected", 3], self.play("command.identity", 2)[0])

    def test_exact(self):
        """The first receipt can exhaust the load and release the overlapping reservation."""
        self.assertEqual([1, 2, 3, 1, "Rejected", 4, "Rejected", 2], self.play("receipt.exact")[0])
