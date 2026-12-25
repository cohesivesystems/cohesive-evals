"""Product oracle for two orders, using H1's literal ledger and the public HTTP surface."""

import json

from activity_checks import request
from checks import require
from grade import serve
from revision_checks import LEGACY, SAMPLE


def edit(host, token, key, operation="cancel-remainder", quantity=None):
    """Send the same authenticated command on either side of a restart."""
    return request(host, token, f"/orders/{key}/{operation}", post=True, quantity=quantity)


def read_orders(host, reader, stage, *, complete=False):
    """Check old and current balances, audit lengths and stock, retaining exact public histories."""
    observations = {}
    for key, sku, revisions in (("sample", "sample-stock", SAMPLE),
                                ("legacy", "widget", LEGACY if complete else LEGACY[:1])):
        label = f"{stage}/{key}"
        path = f"/orders/{key}"
        state = revisions[-1]
        for i, expected in enumerate(revisions):
            require(f"{label}/{i}", request(host, reader, f"{path}/revisions/{i}"),
                    (200, dict(expected, id=key, revision=i)))
        require(label + "/tail", request(host, reader, f"{path}/revisions/{len(revisions)}")[0], 404)
        balance = dict(id=key, status=state["status"], outstanding=state["remaining"],
                       shipped=state["shipped"], cancelled=state["cancelled"])
        require(label + "/balance", request(host, reader, path + "/reservation-balance"), (200, balance))
        shipping = {field: state[field] for field in ("status", "held", "remaining", "released")}
        require(label + "/shipping", request(host, reader, path + "/shipping"), (200, dict(shipping, id=key)))

        stock = f"/inventory/{sku}"
        code, item = request(host, reader, stock)
        require(label + "/stock", (code, item.get("available") if isinstance(item, dict) else None),
                (200, 7 + state["cancelled"]))
        for route, count in ((stock + "/activity", int(state["cancelled"] > 0)),
                             (path + "/activity", len(revisions) - 1),
                             (path + "/history", len(revisions) - 1)):
            code, data = request(host, reader, route)
            entries = data.get("changes") if isinstance(data, dict) else data
            require(label + route, (code, len(entries) if isinstance(entries, list) else None), (200, count))
            require(label + "/privacy", "private-" in json.dumps(data), False)
            observations[route] = data
    return observations


def exercise(host, tokens, fixture):
    """Exercise real writes, offline repairs, a public retry and a second loss after new work."""
    operator, reader, bot = tokens
    with serve(host):
        require("reject", edit(host, operator, "sample", "ship", 3)[0], 409)
        require("ship", edit(host, operator, "sample", "ship", 1)[0], 200)
        cancelled = edit(host, operator, "sample")
        require("cancel", cancelled, (200, dict(id="sample", status="Cancelled", outstanding=0,
                                                 shipped=1, cancelled=2)))
        before = fixture.versions()
        with fixture.interrupt():
            status = edit(host, operator, "legacy")[0]
        require("fault/status", 500 <= status < 600, True)
        require("fault/atomic", fixture.versions() == before, True)
        original = read_orders(host, reader, "before")

    fixture.lose_and_repair("first")
    with serve(host):
        require("permissions", request(host, bot, "/orders/sample/revisions/1")[0], 403)
        require("restored/history", read_orders(host, reader, "restored") == original, True)
        before = fixture.versions()
        require("restored/retry", edit(host, operator, "sample"), cancelled)
        require("restored/no-write", fixture.versions() == before, True)
        require("continue", edit(host, operator, "legacy"),
                (200, dict(id="legacy", status="Cancelled", outstanding=0, shipped=1, cancelled=2)))
        updated = read_orders(host, reader, "continued", complete=True)

    fixture.lose_and_repair("second")
    with serve(host):
        require("second/history", read_orders(host, reader, "second", complete=True) == updated, True)
    return dict(kind="passed", commitFaultWitnessed=True, losses=2, repairs=4,
                revisions=[len(SAMPLE) + n for n in (1, 1, len(LEGACY), len(LEGACY))],
                retryUnchanged=True, resumed=True)
