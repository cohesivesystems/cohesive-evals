"""Independent decisions reused across sequential and warehouse fulfillment pilots."""
from collections import Counter


def quantity(status,held,remaining,released):
    """Compute the published amount directly from the independent product rule."""
    return (released if held else remaining) if status=="Packed" else 0


def expected(case):
    """Compute the independent public outcome for a single contract input."""
    remaining = case['Remaining']
    quantity = case['Quantity']
    accepted = case['Status'] == 'Packed' and not case['Hold'] and 1 <= quantity <= remaining
    after = remaining - quantity if accepted else remaining
    return dict(Accepted=accepted, Status='Shipped' if accepted and after == 0 else case['Status'],
                Id='order-A', Hold=case['Hold'], Remaining=after)


def observation(case):
    """Independent shipping contract: preserve identity and hold, advance only a clear Packed order."""
    accepted = case['Status'] == 'Packed' and not case['Hold']
    return dict(Accepted=accepted, Status='Shipped' if accepted else case['Status'], Id='order-A', Hold=case['Hold'])


def step(state, command):
    """Predict acceptance and the next public state from the pinned contract alone."""
    status, held, remaining = state
    if command in ('Pack', 'Unpack') and status in ('Submitted', 'Packed'):
        return True, ('Packed' if command == 'Pack' else 'Submitted', held, remaining)
    if status == 'Packed':
        if command in ('Hold', 'Release'):
            return True, (status, command == 'Hold', remaining)
        if command.startswith('Ship:') and not held:
            quantity = int(command.split(':')[1])
            if 1 <= quantity <= remaining:
                left = remaining - quantity
                return True, ('Packed' if left else 'Shipped', held, left)
    return False, state


def expected_rows(orders, reservations, inventory):
    """Join independent seed and command facts; preserve an empty order as a single null row."""
    rows = []
    for order in sorted(orders):
        matches = sorted((r for r in reservations if r["orderId"] == order), key=lambda r: r["id"])
        rows.extend([[order, r["id"], r["sku"], r["quantity"], inventory[r["sku"]]] for r in matches]
                    or [[order, None, None, None, None]])
    return rows


# Strings starting with Order are the contract's conflict codes; other values are destinations.
TABLE = {
    'Draft': {'submit': 'Submitted', 'cancel': 'Cancelled', 'pack': 'OrderNotPackable', 'unpack': 'OrderNotUnpackable'},
    'Submitted': {'submit': 'OrderNotDraft', 'cancel': 'OrderNotCancellable', 'pack': 'Packed', 'unpack': 'Submitted'},
    'Packed': {'submit': 'OrderNotDraft', 'cancel': 'OrderNotCancellable', 'pack': 'Packed', 'unpack': 'Submitted'},
    'Cancelled': {'submit': 'OrderCancelled', 'cancel': 'Cancelled', 'pack': 'OrderNotPackable', 'unpack': 'OrderNotUnpackable'},
}


def pick_page(location, orders, stock):
    """Select the first fifty eligible tickets from one location's source facts."""
    eligible = []
    for order in orders:
        if not order["packed"] or order["held"] or not order["lines"]:
            continue
        need = Counter()
        for sku, quantity in order["lines"]:
            need[sku] += quantity
        if all(stock.get(sku, 0) >= total for sku, total in need.items()):
            eligible.append(dict(orderId=order["id"], priority=order["priority"]))
    return sorted(eligible, key=lambda row: (-row["priority"], row["orderId"]))[:50]


def fulfill(status, sku, quantity, available, limit, quarantined, reservedSku, reservedQuantity):
    """Resolve replay, inventory and lifecycle precedence before a new reservation."""
    if status is None:
        return "OrderMissing"
    if reservedSku is not None:
        if reservedSku == sku and reservedQuantity == quantity and status == "Submitted":
            return "ReservedAndSubmitted"
        return "ReservationConflict"
    if available is None:
        return "InventoryMissing"
    if quantity <= 0:
        return "InvalidQuantity"
    if quarantined:
        return "InventoryQuarantined"
    if limit is not None and quantity > limit:
        return "QuantityLimitExceeded"
    if quantity > available:
        return "InsufficientStock"
    if status == "Cancelled":
        return "OrderCancelled"
    if status != "Draft":
        return "OrderRejected"
    return "ReservedAndSubmitted"
