"""Check every mixed placement attempt against a deterministic stock and order history."""

import json
from dataclasses import dataclass
from enum import Enum, auto
from statistics import median

SCENARIOS = (("single", 1, 16), ("parallel", 8, 16))
REQUESTS_PER_SKU = 8
EXAMPLES = {
    "Placed": "exact-stock",
    "Replay": "replay-before-debit",
    "Conflict": "conflict-before-debit",
    "Rejected": "insufficient-before-stale",
    "Missing": "missing-before-debit",
    "Stale": "revision-mismatch",
}


class Schedule(Enum):
    """Keep the write dependencies fixed while moving the four read-only decisions."""

    FIXED = auto()
    ROTATED = auto()
    TRANSACTION_END = auto()


@dataclass(frozen=True)
class Attempt:
    """Specify the request and database snapshot expected on entry to one attempt."""

    request: dict
    outcome: str
    before: dict | None
    prior: dict | None = None

    def execution(self, examples):
        """Reuse independently specified branch histories with this attempt's concrete values."""
        return {
            **examples[EXAMPLES[self.outcome]]["Execution"],
            "Id": self.request["Id"],
            "Attempt": f"attempt-{self.request['Expected']}",
            "Before": self.before,
            "Prior": self.prior,
        }


def sequence(group):
    """Derive the eight initial attempts and the successful retry for one SKU."""
    sku = f"sku{group}"
    available = 192
    orders = []
    stocks = []
    for revision in range(4):
        number = group + 16 * revision
        quantity = 1 + number % 3
        orders.append(
            {"Id": f"o{number}", "Sku": sku, "Quantity": quantity, "Expected": revision}
        )
        stocks.append(
            {"Id": sku, "Tenant": "local", "Available": available, "Revision": revision}
        )
        available -= quantity
    first, second, third, fourth = orders
    prior = {
        "Id": first["Id"],
        "Tenant": "local",
        "Sku": sku,
        "Quantity": first["Quantity"],
        "Status": "Submitted",
    }
    return (
        Attempt(first, "Placed", stocks[0]),
        Attempt(first, "Replay", stocks[1], prior),
        Attempt(
            {**first, "Quantity": first["Quantity"] + 1}, "Conflict", stocks[1], prior
        ),
        Attempt({**second, "Quantity": 193}, "Rejected", stocks[1]),
        Attempt({**first, "Sku": "absent"}, "Missing", None),
        Attempt({**second, "Expected": 0}, "Stale", stocks[1]),
        Attempt(third, "Placed", stocks[2]),
        Attempt(fourth, "Placed", stocks[3]),
        Attempt(second, "Placed", stocks[1]),
    )


def expected(examples, schedule, number):
    """Match the archive layout with first attempts followed by one retry per SKU."""
    groups = [sequence(index) for index in range(16)]
    attempts = []
    for sku, group in enumerate(groups):
        # Each group has one successful debit before its read-only requests.
        # Only those four requests can move without changing the stock history.
        reads = group[1:5]
        shift = (sku + number) % len(reads) if schedule != Schedule.FIXED else 0
        attempts.append(group[0])
        attempts.extend(reads[shift:] + reads[:shift])
        attempts.extend(group[5:-1])
    retries = [int(a.outcome == "Stale") for a in attempts]
    attempts.extend(group[-1] for group in groups)
    return {
        "inputs": [a.request for a in attempts],
        "results": [a.outcome for a in attempts],
        "records": [a.execution(examples) for a in attempts],
        "retries": retries,
    }


def check(row, reference, *, evidence):
    """Reject wrong attempts, missing records and changed results before computing path medians."""
    for key, values in reference.items():
        if key == "records" and not evidence:
            values = None
        # Compare JSON types strictly, including true versus the integer one.
        if json.dumps(row[key], sort_keys=True) != json.dumps(values, sort_keys=True):
            raise ValueError(f"Incorrect mixed placement {key} for {row['arm']}")
    durations = {outcome: [] for outcome in EXAMPLES}
    initial = reference["results"][: len(row["ticks"])]
    for result, ticks in zip(initial, row["ticks"], strict=True):
        durations[result].append(ticks)
    # The timer on a stale attempt also includes the refresh and second commit.
    return {name: median(values) / 1000 for name, values in durations.items()}
