"""Public hold and release checks. Supply --seed or the URL of a freshly seeded host."""

SEED = {"orders": [{"id": key, "status": "Draft"} for key in ("demo-h", "demo-submit")],
        "inventory": [{"sku": "demo-stock", "available": 4}], "reservations": []}


def exercise(Client, url):
    """Observe held reads, competing rejections, release, replay and direct submission."""
    client = Client(url)
    post = "/orders/demo-h/"
    stock = client.request("GET", "/inventory/demo-stock")
    assert stock[0] == 200 and stock[1]["available"] == 4

    def conflict(command, code):
        """Only the conflict status and code are contractual."""
        status, body = client.request("POST", post + command)
        assert status == 409 and isinstance(body, dict) and body.get("code") == code, (command, status, body)
        client.observations.append(dict(check=command, status=status, body=body))

    def view(status):
        """Require a coherent order with no hypothetical reservation."""
        summary = dict(id="demo-h", status=status)
        client.expect("summary", "GET", "/orders/demo-h", 200, expected=summary)
        client.expect("details", "GET", post + "details", 200, expected=dict(summary, reservations=[]))
        client.expect("availability", "GET", post + "availability", 200, expected=[])

    for command in ("hold", "release-hold"):
        client.expect("missing", "POST", "/orders/missing-demo/" + command, 404)
    for _ in range(2):
        client.expect("hold", "POST", post + "hold", 200, expected=dict(id="demo-h", status="OnHold"))
    conflict("submit", "OrderOnHold")
    client.fulfill("demo-short", "demo-h", "demo-stock", 5, "InsufficientStock")
    request, receipt = client.fulfill("demo-held", "demo-h", "demo-stock", 2, "OrderOnHold")
    assert client.request("GET", "/inventory/demo-stock") == stock
    view("OnHold")
    for _ in range(2):
        client.expect("release", "POST", post + "release-hold", 200, expected=dict(id="demo-h", status="Draft"))
    view("Draft")
    client.expect("replay", "POST", "/fulfillment", 202, request, expected=receipt)
    client.expect("retained", "GET", receipt["resultUrl"], 200,
                  expected=dict(status="Rejected", outcome="OrderOnHold"))
    client.fulfill("demo-after", "demo-h", "demo-stock", 2, "ReservedAndSubmitted")
    for command, code in (("hold", "OrderNotHoldable"), ("release-hold", "OrderHoldNotReleasable")):
        conflict(command, code)
    for command, status in (("hold", "OnHold"), ("release-hold", "Draft"), ("submit", "Submitted")):
        client.expect(command, "POST", "/orders/demo-submit/" + command, 200,
                      expected=dict(id="demo-submit", status=status))
    return client.observations


if __name__ == "__main__":
    from visible_suite import standalone
    standalone(SEED, exercise)
