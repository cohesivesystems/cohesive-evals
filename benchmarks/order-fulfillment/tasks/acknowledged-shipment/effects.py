"""Apply the selected shipment oracle to each first delivery."""
from dataclasses import asdict, dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles import effects
from cohesive_evals.oracles.queries import query


@dataclass(frozen=True)
class Order(effects.Order):
    """Preserve the receipt grader's immutable order API."""

    def ship(self, quantity):
        """Return the predicted order and terminal receipt status."""
        reply = query("acknowledged-shipment", "ship", dict(order=asdict(self), quantity=quantity))
        return Order(**reply["order"]), reply["outcome"]
