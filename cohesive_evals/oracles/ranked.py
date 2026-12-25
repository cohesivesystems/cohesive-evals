"""Calculate complete ranked pages from public business facts without reading implementation storage."""
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    """Lifecycle facts from the public shipping contract for one order."""
    status: str
    remaining: int
    held: bool = False
    released: int = 0


def page(location, orders, assignments, lines, stock):
    """Sum each ticket's actionable units and return the first fifty eligible orders in ordinal order."""
    eligible = []
    for key, (site, priority) in assignments.items():
        order = orders.get(key)
        if site != location or order is None or order.status != "Packed" or order.remaining <= 0:
            continue
        if order.held and order.released < order.remaining:
            continue
        demand = Counter()
        for sku, quantity in lines.get(key, ()):
            demand[sku] += quantity
        if sum(demand.values()) != order.remaining:
            continue
        if all(stock.get((site, sku), 0) >= qty for sku, qty in demand.items()):
            eligible.append((key, priority))
    eligible.sort(key=lambda item: (-item[1], item[0].encode("utf-16-be")))
    return [dict(orderId=key, priority=priority) for key, priority in eligible[:50]]
