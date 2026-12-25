"""Reconstruct legal lock observations for competing orders without picking a winner."""

import json
from collections import Counter
from enum import Enum, auto
from statistics import median

from cohesive_evals.order_mixed import Attempt

CLIENTS = 8
SKUS = 16
UNITS = {"last": 1, "scarce": 4, "duplicates": 2, "conflicts": 2}
SCENARIOS = tuple((name, CLIENTS, SKUS) for name in UNITS)
FINALS = {
    "last": {"Placed": 1, "Rejected": 7},
    "scarce": {"Placed": 4, "Rejected": 4},
    "duplicates": {"Placed": 2, "Replay": 2, "Rejected": 4},
    "conflicts": {"Placed": 1, "Replay": 3, "Conflict": 4},
}


class Launch(Enum):
    """Distinguish a fixed starting lane from a balanced rotation over lanes."""

    FIXED = auto()
    ROTATED = auto()


def equal(actual, expected):
    """Compare JSON values exactly, distinguishing booleans from numbers."""
    return json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


def request(name, index):
    """Construct the fixed order identity and quantity before observing a revision."""
    key = index
    if name == "duplicates":
        key = index // 2
    elif name == "conflicts":
        key = index // CLIENTS
    quantity = 2 if name == "conflicts" and index % 2 else 1
    return {"Id": f"o{key}", "Sku": f"sku{index // CLIENTS}", "Quantity": quantity}


def states(name, histories, sku):
    """Rebuild stock and prior orders from the contiguous winning revision chain."""
    winners = {}
    outcomes = Counter()
    for history in histories:
        final = history["attempts"][-1]
        outcomes[final["outcome"]] += 1
        if final["outcome"] == "Placed":
            revision = final["read"]["Revision"]
            if type(revision) is not int or revision in winners:
                raise ValueError("Multiple debits at one revision")
            winners[revision] = history
    if outcomes != FINALS[name] or set(winners) != set(range(len(winners))):
        raise ValueError("Impossible race outcomes or skipped revision")

    remaining = UNITS[name]
    orders = {}
    snapshots = []
    for revision in range(len(winners) + 1):
        stock = {
            "Id": sku,
            "Tenant": "local",
            "Available": remaining,
            "Revision": revision,
        }
        snapshots.append((stock, orders.copy()))
        if revision == len(winners):
            break
        winner = winners[revision]
        key = winner["Id"]
        remaining -= winner["Quantity"]
        if key in orders or remaining < 0:
            raise ValueError("Duplicate order or oversold inventory")
        orders[key] = {
            "Id": key,
            "Tenant": "local",
            "Sku": sku,
            "Quantity": winner["Quantity"],
            "Status": "Submitted",
        }
    return snapshots


def decision(command, stock, orders):
    """Apply replay precedence, quantity and revision rules at one possible locked state."""
    prior = orders.get(command["Id"])
    if prior:
        outcome = "Replay" if prior["Quantity"] == command["Quantity"] else "Conflict"
    elif command["Quantity"] > stock["Available"]:
        outcome = "Rejected"
    elif command["Expected"] != stock["Revision"]:
        outcome = "Stale"
    else:
        outcome = "Placed"
    return Attempt(command, outcome, stock, prior)


def check_history(history, snapshots, examples, evidence, earliest, latest):
    """Require a legal locked state between the initial read and the next refresh."""
    attempts = history["attempts"]
    for i, attempt in enumerate(attempts):
        revision = attempt["read"]["Revision"]
        if (
            type(revision) is not int
            or not earliest <= revision <= latest
            or not equal(attempt["read"], snapshots[revision][0])
        ):
            raise ValueError("Impossible stock read")
        last = i + 1 == len(attempts)
        upper = latest if last else attempts[i + 1]["read"]["Revision"]
        if (
            type(upper) is not int
            or upper > latest
            or (not last and upper <= revision)
            or (attempt["outcome"] == "Stale") != (not last)
        ):
            raise ValueError("Invalid retry or non-advancing revision")
        command = {key: history[key] for key in ("Id", "Sku", "Quantity")}
        command["Expected"] = revision
        # The read is outside the lock. Multiple winners can commit before
        # acquisition. Npgsql has no journal, so check feasibility there.
        for state in snapshots[revision : upper + 1]:
            candidate = decision(command, *state)
            if candidate.outcome != attempt["outcome"]:
                continue
            record = candidate.execution(examples) if evidence else None
            if equal(attempt["record"], record):
                break
        else:
            raise ValueError("Impossible race decision or execution evidence")


def check(row, examples, launch, *, evidence):
    """Verify wave boundaries, request histories and retry counts before reporting costs."""
    name = row["name"]
    histories = row["histories"]
    starts = row["starts"]
    if (
        type(row["units"]) is not int
        or row["units"] != UNITS[name]
        or len(histories) != CLIENTS * SKUS
        or len(starts) != len(histories)
        or any(type(t) is not int for t in starts)
    ):
        raise ValueError("Incomplete stock race")
    for index, history in enumerate(histories):
        expected = request(name, index)
        if (
            not equal({key: history[key] for key in expected}, expected)
            or not 1 <= len(history["attempts"]) <= UNITS[name]
            or len(history["attempts"]) != row["retries"][index] + 1
        ):
            raise ValueError("Wrong race request or attempt count")

    previous = overlap = 0
    quantities = Counter()
    for wave in range(SKUS):
        block = slice(wave * CLIENTS, (wave + 1) * CLIENTS)
        begins = starts[block]
        ends = [t + dt for t, dt in zip(begins, row["ticks"][block], strict=True)]
        first = (wave + row["round"]) % CLIENTS if launch == Launch.ROTATED else 0
        if begins[first:] + begins[:first] != sorted(begins):
            raise ValueError("Unexpected client launch order")
        if min(begins) < previous or max(ends) > row["elapsed"]:
            raise ValueError("Overlapping waves or invalid clock")
        overlap += int(max(begins) < min(ends))
        previous = max(ends)
        snapshots = states(name, histories[block], f"sku{wave}")
        # A read must include all winners already finished when it began.
        # It cannot include any winner whose request had yet to start at return.
        winners = {}
        for lane, history in enumerate(histories[block]):
            final = history["attempts"][-1]
            if final["outcome"] == "Placed":
                winners[final["read"]["Revision"]] = lane
                quantities[history["Quantity"]] += 1
        for lane, history in enumerate(histories[block]):
            earliest = max(
                (v + 1 for v, other in winners.items() if ends[other] <= begins[lane]),
                default=0,
            )
            latest = min(
                (v for v, other in winners.items() if begins[other] >= ends[lane]),
                default=len(winners),
            )
            check_history(history, snapshots, examples, evidence, earliest, latest)
    if not overlap:
        raise ValueError("No wave with all clients in flight")
    return {
        "overlap": overlap,
        "maxRetries": max(row["retries"]),
        "quantities": quantities,
    }


def summary(batches, arms):
    """Report contention and verified terminal counts for each arm separately."""
    return {
        "race": {
            arm: {
                "allClientsInFlight": sum(row[arm]["overlap"] for row in batches),
                "waves": len(batches) * SKUS,
                "ordersByQuantity": {
                    str(quantity): sum(
                        row[arm]["quantities"][quantity] for row in batches
                    )
                    for quantity in (1, 2)
                },
                "retries": sum(row[arm]["retries"] for row in batches),
                "medianRetriesPerBatch": median(row[arm]["retries"] for row in batches),
                "maxRetriesPerRequest": max(row[arm]["maxRetries"] for row in batches),
            }
            for arm in arms
        }
    }
