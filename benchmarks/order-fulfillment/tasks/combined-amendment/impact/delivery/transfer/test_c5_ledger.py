"""Challenge the independent C5 oracle with defective provider histories."""

from copy import deepcopy
import unittest

from transfer_checks import CASES, ledger, prior


class TransferTests(unittest.TestCase):
    """Validate synthetic traces without starting any candidate."""

    def test_mutations(self):
        """Reject premature release, key rotation, invented receipts, double effect and leaked stock."""
        request = dict(orderId="o", provider="harbor", quantity=1, **{"from": "west", "to": "east"})
        rows = [dict(action="reserve", key="m-reserve", body=dict(request, reference=""), fresh=True,
                     receipt="ticket-1", held=True, stock={"o": {"west": "original", "east": "ticket-1"}}),
                dict(action="release", key="m-release", body=dict(request, reference="ticket-1"), fresh=True,
                     receipt="Released", held=False, stock={"o": {"east": "ticket-1"}})]
        case = CASES["reserve-lost"]
        self.assertEqual(ledger(case, "o", rows, "m"), "m")
        for index, field, value in [(1, "key", "other"), (1, "body", request), (0, "stock", {}),
                                    (1, "receipt", "Refused"), (0, "held", False)]:
            bad = deepcopy(rows)
            bad[index][field] = value
            with self.subTest(field=field), self.assertRaises(prior.i7.prior.WrongObservation):
                ledger(case, "o", bad, "m")
        for bad in (rows[::-1], rows + rows, rows[:1]):
            with self.assertRaises(prior.i7.prior.WrongObservation):
                ledger(case, "o", bad, "m")
