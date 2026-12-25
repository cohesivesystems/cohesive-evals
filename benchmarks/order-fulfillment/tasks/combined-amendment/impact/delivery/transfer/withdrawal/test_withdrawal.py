"""Negative controls for the withdrawal ledger, independent of any transfer implementation."""

from copy import deepcopy
import unittest

from withdrawal_checks import SCHEDULE, ledger, prior


class WithdrawalControls(unittest.TestCase):
    """Require the original hold to survive and distinguish refusal from an unresolved reserve."""

    def test_confirmation(self):
        """Reject release instead of undo, duplicate effects, wrong provider, lost stock and ticket substitution."""
        request = dict(orderId="o", provider="harbor", quantity=1, **{"from": "west", "to": "east"})
        rows = [
            dict(action="reserve", key="m-reserve", body=dict(request, reference=""), fresh=True,
                 receipt="ticket-1", held=True, stock={"o": {"west": "original", "east": "ticket-1"}}),
            dict(action="undo", key="m-undo", body=dict(request, reference="ticket-1"), fresh=True,
                 receipt="Undone", held=True, stock={"o": {"west": "original"}}),
        ]
        case = SCHEDULE["confirmed"]
        self.assertEqual(ledger(case, "o", rows, "m"), "m")
        defects = [rows[:1], rows + rows[1:]]
        for field, value in [("action", "release"), ("key", "x-undo"), ("stock", {}),
                             ("body", dict(request, reference="invented")),
                             ("body", dict(request, provider="delta", reference="ticket-1"))]:
            broken = deepcopy(rows)
            broken[1][field] = value
            defects.append(broken)
        for i, broken in enumerate(defects):
            with self.subTest(index=i), self.assertRaises(prior.i7.prior.WrongObservation):
                ledger(case, "o", broken, "m")
        refusal = dict(rows[0], receipt="Refused", stock={"o": {"west": "original"}})
        self.assertEqual(ledger(SCHEDULE["refused"], "o", [refusal], "m"), "m")
        with self.assertRaises(prior.i7.prior.WrongObservation):
            ledger(SCHEDULE["refused"], "o", [refusal, rows[1]], "m")
