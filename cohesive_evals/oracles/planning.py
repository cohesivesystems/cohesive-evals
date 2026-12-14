"""Derive a feasible split of one requested shipment from the real order's authorized quantity."""


def expected(order, requested, shippable):
    """Return the exact maximal shipment and outstanding review quantity for valid public inputs."""
    if not order or not order.strip() or requested <= 0 or shippable < 0:
        raise ValueError("Expected an order, positive requested quantity and nonnegative availability")
    immediate = min(requested, shippable)
    return dict(orderId=order, requested=requested, shipNow=immediate, supervisorReview=requested-immediate)
