"""Public review checks. Supply --seed or the URL of a freshly seeded host."""

ORDER_DEFAULTS = {"reviewMarked": False}
SEED = {"orders": [{"id": key, "status": "Draft"} for key in ("demo-l", "demo-direct", "demo-other")],
        "inventory": [{"sku": "demo-stock", "available": 4}], "reservations": []}


def exercise(Client, url):
    """Check independent marker state across direct submission, fulfillment and replay."""
    client = Client(url)

    def toggle(order, marked):
        """Expect the exact command response, including a JSON Boolean."""
        path = "/orders/" + order + ("/mark-reviewed" if marked else "/clear-review")
        client.expect(path, "POST", path, 200, expected=dict(id=order, marked=marked))

    def view(marked, status="Draft"):
        """Check the summary, details and actual reservation facts together."""
        summary = dict(id="demo-l", status=status, reviewMarked=marked)
        rows, availability = [], []
        if status == "Submitted":
            facts = dict(sku="demo-stock", quantity=2, availableStock=2)
            rows.append(dict(id="demo-l", **facts))
            availability.append(dict(reservationId="demo-l", **facts))
        client.expect("summary", "GET", "/orders/demo-l", 200, expected=summary)
        client.expect("details", "GET", "/orders/demo-l/details", 200,
                      expected=dict(summary, reservations=rows))
        client.expect("availability", "GET", "/orders/demo-l/availability", 200, expected=availability)

    for command in ("mark-reviewed", "clear-review"):
        client.expect("missing", "POST", "/orders/missing-demo/" + command, 404)
    stock = client.request("GET", "/inventory/demo-stock")
    assert stock[0] == 200 and stock[1]["available"] == 4
    view(False)
    for marked in (True, True, False, False, True):
        toggle("demo-l", marked)
        view(marked)
    assert client.request("GET", "/inventory/demo-stock") == stock
    for order, marked in (("demo-direct", True), ("demo-other", False)):
        if marked:
            toggle(order, True)
        client.expect("submit", "POST", "/orders/" + order + "/submit", 200,
                      expected=dict(id=order, status="Submitted", reviewMarked=marked))
    request, receipt = client.fulfill("demo-marked", "demo-l", "demo-stock", 2, "ReservedAndSubmitted")
    view(True, "Submitted")
    toggle("demo-l", False)
    view(False, "Submitted")
    client.expect("replay", "POST", "/fulfillment", 202, request, expected=receipt)
    client.expect("retained", "GET", receipt["resultUrl"], 200,
                  expected=dict(status="Submitted", outcome="ReservedAndSubmitted"))
    client.expect("independent", "GET", "/orders/demo-direct", 200,
                  expected=dict(id="demo-direct", status="Submitted", reviewMarked=True))
    return client.observations


if __name__ == "__main__":
    from visible_suite import standalone
    standalone(SEED, exercise)
