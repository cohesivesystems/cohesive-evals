"""Public check for a review marker on a cancelled order."""

SEED = {"orders": [{"id": "demo-cancel", "status": "Draft"}], "inventory": [], "reservations": []}


def exercise(Client, url):
    """Both first and repeated cancellation return the current augmented summary."""
    client = Client(url)
    client.expect("mark", "POST", "/orders/demo-cancel/mark-reviewed", 200,
                  expected=dict(id="demo-cancel", marked=True))
    for _ in range(2):
        client.expect("marked cancellation", "POST", "/orders/demo-cancel/cancel", 200,
                      expected=dict(id="demo-cancel", status="Cancelled", reviewMarked=True))
    return client.observations
