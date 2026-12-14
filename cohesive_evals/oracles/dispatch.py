"""Compute dispatch action offers independently from the serialized shipping facts and product rules."""


def offer(order_id, status, held, remaining, released):
    """Return accepted operations and inclusive quantity bounds for a committed order snapshot."""
    commands = {
        "Draft": ("cancel", "submit"),
        "Submitted": ("pack", "unpack"),
        "Packed": ("hold", "pack", "release", "unpack"),
        "Cancelled": ("cancel",),
        "Shipped": (),
    }[status]
    actions = [dict(name=name) for name in commands]
    if status == "Packed":
        maxima = {"ship": released if held else remaining, "release-quantity": remaining - released if held else 0}
        actions.extend(dict(name=name, minQuantity=1, maxQuantity=limit)
                       for name, limit in maxima.items() if limit > 0)
    return dict(orderId=order_id, actions=sorted(actions, key=lambda action: action["name"]))
