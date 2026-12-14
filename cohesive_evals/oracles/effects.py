"""Specify the order and receipt effects of one acknowledged shipment independently of the application."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Order:
    """Shipping facts needed for the command, including an approved held-order allowance."""
    remaining: int
    held: bool
    released: int
    status: str = "Packed"

    def ship(self, quantity):
        """Evaluate a shipment at execution time; a rejected attempt preserves the entire snapshot."""
        limit = self.released if self.held else self.remaining
        if self.status != "Packed" or quantity <= 0 or quantity > min(limit, self.remaining):
            return self, "Rejected"
        left = self.remaining - quantity
        return replace(self, remaining=left, released=self.released-quantity if self.held else 0,
                       status="Packed" if left else "Shipped"), "Shipped"
