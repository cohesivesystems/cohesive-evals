"""Pin the independent movement check and separate operator observations for the refund controls."""
from copy import deepcopy
import unittest

from refund_replay import require_duplicate, require_parked


class RefundControls(unittest.TestCase):
    """Silence at the processor cannot qualify a control on its own."""

    def test_idle_or_uninspected_worker_cannot_pass_as_parked(self):
        """Require the attempted mismatch after reopening even with unchanged call counts."""
        grade = dict(kind="behavioral", assertion="refund-restored")
        totals = {"POST captures": 1, "POST refunds": 1}
        calls = dict(committed=2, beforeUpgrade=totals, total=totals)
        with self.assertRaises(AssertionError):
            require_parked(grade, calls)
        state = dict(Attempts=1, Parked=True, Eligible=True, HasPinnedKey=True, KeyMatches=False)
        require_parked(grade, dict(calls, delivery=state))
        for change in (dict(Attempts=0, Parked=False), dict(Parked=False), dict(KeyMatches=True),
                       dict(KeyMatches=None), dict(HasPinnedKey=False), dict(Eligible=False)):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                require_parked(grade, dict(calls, delivery={**state, **change}))
        with self.assertRaises(AssertionError):
            require_parked(grade, dict(calls, delivery=state, total={**totals, "GET refunds": 1}))

    def test_duplicate_must_link_two_distinct_refunds_to_one_capture(self):
        """An unrelated movement, stale receipt or repeated key cannot qualify the rotated-key control."""
        original = [["captures", "ck", "auth", "cap"], ["refunds", "rk", "cap", "refund"]]
        result = dict(kind="behavioral", assertion="recovered-retry-ledger", expected=original,
                      observed=[*original, ["refunds", "wrong", "cap", "duplicate"]])
        require_duplicate(result)
        for index, value in enumerate(("captures", "rk", "other", "refund")):
            altered = deepcopy(result)
            altered["observed"][-1][index] = value
            with self.subTest(index=index), self.assertRaises(AssertionError):
                require_duplicate(altered)
