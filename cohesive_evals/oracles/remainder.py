"""Independent single-line ledger for shipping, cancelling and duplicate delivery at the carried checkpoint."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Ledger:
    """Store economic facts independently of either application's tables or transition rules."""
    shipped: int = 1
    cancelled: int = 0
    outstanding: int = 2
    allowance: int = 1
    available: int = 7


def apply(before, operation):
    """Model one serial completion; unsuccessful operations leave every ledger field unchanged."""
    if operation == "cancel":
        if before.cancelled:
            return 200, before
        if before.outstanding == 0:
            return 409, before
        return 200, replace(before, cancelled=before.outstanding, outstanding=0, allowance=0,
                            available=before.available + before.outstanding)
    if operation == "ship":
        if before.allowance == 0:
            return 409, before
        return 200, replace(before, shipped=before.shipped+1, allowance=before.allowance-1,
                            outstanding=before.outstanding-1)
    if operation == "restart":
        return None, before
    raise ValueError(f"Unknown ledger operation: {operation}")


def serial_outcomes(transition=apply):
    """Return all legal final observations and individual statuses for a concurrent ship and cancel."""
    result = set()
    for path in (("ship", "cancel"), ("cancel", "ship")):
        state = Ledger()
        replies = {}
        for operation in path:
            replies[operation], state = transition(state, operation)
        result.add((replies["ship"], replies["cancel"], state))
    return result
