"""Paired behavioral changes kept exclusively in evaluator storage and anchored on the qualified checkpoint."""
from pathlib import Path

# Each counterpart changes the same business obligation; qualification compares complete traces across both realizations.
PANEL = {
    "exact-allowance-rejected": (
        ("quantity <= Remaining - Released", "quantity < Remaining - Released"),
        ("input.Quantity <= order.Remaining - order.Released", "input.Quantity < order.Remaining - order.Released")),
    "grant-overwrites-balance": (
        ("Released = Released + quantity", "Released = quantity"),
        ("order.Released + input.Quantity)", "input.Quantity)")),
    "rehold-retains-allowance": (
        ("ShippingHold = true, Released = 0", "ShippingHold = true, Released = Released"),
        (".Set(order => order.Released, 0)", '.Set(new("reset/grant"), order => order.Released, (order,input) => input.Held ? order.Released : 0)' )),
    "shipment-retains-allowance": (
        ("ShippingHold ? Released - quantity : Released", "Released"),
        ("order.ShippingHold ? order.Released - input.Quantity : 0", "order.Released")),
    "grant-ignores-existing-allowance": (
        ("quantity <= Remaining - Released", "quantity <= Remaining"),
        ("input.Quantity <= order.Remaining - order.Released", "input.Quantity <= order.Remaining")),
    "zero-grant-accepted": (
        ("ShippingHold && quantity > 0 &&", "ShippingHold && quantity >= 0 &&"),
        ("input.Quantity > 0, (_, _) => ReleaseOutcome.InvalidQuantity", "input.Quantity >= 0, (_, _) => ReleaseOutcome.InvalidQuantity")),
}


def plant(work, arm, name):
    """Change exactly one verified source anchor in a disposable copy; ambiguous changes are infrastructure failures."""
    native = arm != "conventional"
    path = Path(work)/"src/Fulfillment.Application"/("FulfillmentDomain.cs" if native else "Domain.cs")
    before,after = PANEL[name][int(native)]
    source = path.read_text()
    if source.count(before) != 1:
        raise ValueError(f"{name} expected exactly one anchor in {path.name}")
    path.write_text(source.replace(before,after))
