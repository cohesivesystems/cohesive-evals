"""Expected I8 reports from the controlled schedule, independent of both pollers and their cursors."""

from dataclasses import dataclass

# First dispatch time in Unix seconds. The two sources intentionally reuse an external ID.
START = 1_800_000_000
FIRST = "partner-a"
SECOND = "partner-b"


@dataclass(frozen=True)
class Dispatch:
    """One logical change with the page that first delivered it and any corrective page."""

    number: int
    revision: int
    minute: int
    page: int
    repaired_on: int | None = None


# Repeated deliveries have no position of their own. The old issue on 17/3 closed
# at page four and the bad resend on page five must not reopen it.
LEDGER = {
    FIRST: (Dispatch(17, 1, 0, 1), Dispatch(17, 2, 2, 2)),
    SECOND: (
        Dispatch(17, 2, 0, 1),
        Dispatch(18, 1, 1, 2),
        Dispatch(17, 3, 1, 2, 4),
        Dispatch(19, 1, 1, 2, 9),
        Dispatch(20, 1, 1, 2),
        Dispatch(18, 2, 3, 3, 8),
        Dispatch(17, 4, 6, 6),
        Dispatch(17, 5, 7, 7),
    ),
}


def expected(partner, pages, now):
    """Grade at a witnessed page barrier and controlled time. Invalid fixture cuts are setup errors."""
    rows = LEDGER[partner]
    if pages not in range(0, 3 if partner == FIRST else 11) or now < START + 10 * 60:
        raise ValueError("Unexpected I8 fixture cut")
    issues = []
    pending = []
    processed = 0
    for position, row in enumerate(rows, 1):
        age = now - START - 60 * row.minute
        if row.page <= pages:
            processed += 1
            if row.repaired_on is None or row.repaired_on <= pages:
                continue
            issues.append(dict(externalId=f"ext-{row.number}", revision=row.revision,
                               reason="InvalidPack", ageSeconds=age))
        pending.append((position, age))
    return dict(partner=partner, announced=len(rows), processed=processed,
                covered=len(rows) - len(pending), through=pending[0][0] - 1 if pending else len(rows),
                lagSeconds=max((age for _, age in pending), default=0), unresolved=issues)
