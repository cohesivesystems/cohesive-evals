"""Public hold and release examples for either age."""

SEED = {"orders": [{"id": "demo-h", "status": "Draft"}],
        "inventory": [{"sku": "demo-stock", "available": 4}], "reservations": []}


def exercise(Client, url):
    """Run after provisioning the example order and SKU on a fresh host."""
    client = Client(url)
    client.expect("hold", "POST", "/orders/demo-h/hold", 200, expected=dict(id="demo-h", status="OnHold"))
    client.expect("held direct", "POST", "/orders/demo-h/submit", 409, expected=dict(code="OrderOnHold"))
    client.fulfill("demo-held", "demo-h", "demo-stock", 2, "OrderOnHold")
    client.expect("release", "POST", "/orders/demo-h/release-hold", 200, expected=dict(id="demo-h", status="Draft"))
    client.fulfill("demo-after", "demo-h", "demo-stock", 2, "ReservedAndSubmitted")
    return client.observations
