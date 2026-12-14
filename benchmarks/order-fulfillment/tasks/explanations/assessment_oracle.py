"""Construct the historical explanation from writer-side facts and the independently ranked page."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ranked"))
from page_oracle import page


def assess(key, order, facts):
    """Resolve reason precedence and evidence, including duplicate line demand and missing stock."""
    orders, assignments, lines, stock = facts
    state = orders[order]
    site, priority = assignments[order]
    demand = Counter()
    for sku, units in lines.get(order, []):
        demand[sku] += units
    items = [dict(sku=sku, required=demand[sku], available=stock.get((site, sku), 0))
             for sku in sorted(demand, key=lambda s: s.encode("utf-16-be"))]
    if state.status != "Packed" or state.remaining <= 0:
        reason = "NotPacked"
    elif state.held and state.released < state.remaining:
        reason = "Held"
    elif sum(demand.values()) != state.remaining:
        reason = "IncompleteTicket"
    elif any(item["required"] > item["available"] for item in items):
        reason = "StockShortage"
    elif order not in {row["orderId"] for row in page(site, *facts)}:
        reason = "BelowCutoff"
    else:
        reason = "Offered"
    return dict(assessmentId=key, orderId=order, warehouse=site, reason=reason, priority=priority,
                status=state.status, remaining=state.remaining, held=state.held, released=state.released, items=items)
