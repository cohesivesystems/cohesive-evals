"""Independent finite shipping specification for step one, starting from the carried held order."""
from collections import deque
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Order:
    """Public state of the synthetic order after a completed command."""
    status: str = "Packed"
    held: bool = True
    remaining: int = 3
    released: int = 0


def step(order, command, quantity=None):
    """Return the expected HTTP status and post-state, including state-preserving rejections."""
    if command in ("ship", "release-quantity") and quantity <= 0:
        return 400, order
    if command == "pack" and order.status in ("Submitted", "Packed"):
        return 200, replace(order, status="Packed")
    if command == "unpack" and order.status == "Submitted":
        return 200, order
    if order.status != "Packed":
        return 409, order
    if command == "unpack":
        return 200, replace(order, status="Submitted")
    if command in ("hold", "release"):
        return 200, replace(order, held=command == "hold", released=0)
    if command == "release-quantity" and order.held and quantity <= order.remaining - order.released:
        return 200, replace(order, released=order.released + quantity)
    if command == "ship" and quantity <= (order.released if order.held else order.remaining):
        remaining = order.remaining - quantity
        return 200, replace(order, remaining=remaining, released=order.released - quantity if order.held else 0,
                            status="Packed" if remaining else "Shipped")
    return 409, order


def explore(max_units=3):
    """Enumerate every reachable abstract state and edge under boundary quantities for this fixture."""
    if max_units < 1:
        raise ValueError("The starting order needs at least one unit")
    commands = [(name, None) for name in ("pack", "unpack", "hold", "release")]
    commands.extend((name, quantity) for name in ("ship", "release-quantity")
                    for quantity in (*range(-1, max_units + 2), 2147483647))
    initial = Order(remaining=max_units)
    pending = deque([initial])
    paths = {initial: ()}
    while pending:
        before = pending.popleft()
        for command, quantity in commands:
            status, after = step(before, command, quantity)
            yield paths[before], before, command, quantity, status, after
            if after not in paths:
                paths[after] = (*paths[before], (command, quantity))
                pending.append(after)
