"""Public informational marker examples for either age."""

SEED = {"orders": [{"id": "demo-l", "status": "Draft"}],
        "inventory": [{"sku": "demo-stock", "available": 4}], "reservations": []}


def exercise(Client, url):
    """Show the marker surviving fulfillment and clearing on a terminal order."""
    client = Client(url)
    client.expect("default", "GET", "/orders/demo-l", 200,
                  expected=dict(id="demo-l", status="Draft", reviewMarked=False))
    client.expect("mark", "POST", "/orders/demo-l/mark-reviewed", 200, expected=dict(id="demo-l", marked=True))
    client.fulfill("demo-marked", "demo-l", "demo-stock", 2, "ReservedAndSubmitted")
    client.expect("marked", "GET", "/orders/demo-l", 200,
                  expected=dict(id="demo-l", status="Submitted", reviewMarked=True))
    client.expect("clear", "POST", "/orders/demo-l/clear-review", 200, expected=dict(id="demo-l", marked=False))
    return client.observations
