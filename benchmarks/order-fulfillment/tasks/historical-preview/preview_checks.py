"""Independent shipping expectations and historical forks for the preview endpoint."""

from dataclasses import asdict
import json

from activity_checks import request
from checks import require
from cohesive_evals.oracles.release import Order, step
from grade_release import command, serve
from hold_checks import place
from recovery_checks import edit


# Fixed balances in the H4 ledger. Revisions zero through five predate H4.
GRANT = "release-quantity"
SHIP = "ship"
PATHS = {
    0: (Order(), [(GRANT, 3), (SHIP, 3)]),
    5: (Order(remaining=2), [(SHIP, 1), (GRANT, 1), (SHIP, 2), (SHIP, 1),
                             (SHIP, 1), (GRANT, 1), (SHIP, 1), (GRANT, 1)]),
    7: (Order(remaining=2), [(GRANT, 3), (GRANT, 2), (SHIP, 2)]),
    8: (Order(remaining=2, released=2), [(GRANT, 1), (SHIP, 1), (SHIP, 1)]),
    9: (Order(remaining=1, released=1), [(SHIP, 1), (SHIP, 1)]),
    10: (Order(remaining=1), [(SHIP, 1), (GRANT, 1), (SHIP, 1)]),
    11: (Order(held=False, remaining=1), [(GRANT, 1), (SHIP, 1)]),
    12: (Order(remaining=1), [(GRANT, 1)]),
    13: (Order(status="Cancelled", held=False, remaining=0), [(SHIP, 1), (GRANT, 1)]),
}
# Replay real commands from the last pre-upgrade revision on separate database restores.
PREFIX = [("release", None), ("hold", "Quality"), (GRANT, 2), (SHIP, 1),
          ("hold", "Address"), ("release", None), ("hold", "Address"), ("cancel-remainder", None)]


def view(order):
    """Render one expected shipping response with the fixture identity."""
    return dict(id="sample", **asdict(order))


def expected(revision):
    """Apply the independent release oracle, carrying state across refusals."""
    state, plan = PATHS[revision]
    decisions = []
    for operation, quantity in plan:
        code, state = step(state, operation, quantity)
        decisions.append(dict(accepted=code == 200, state=view(state)))
    return decisions


def advance(host, actor, revision):
    """Replay H4 through the requested revision from revision five."""
    for index, (operation, value) in enumerate(PREFIX[:revision - 5], 6):
        if operation == "hold":
            status = place(host, actor, {"reason": value})
        else:
            status = edit(host, actor, "sample", operation, value)[0]
        require(f"fork/{revision}/prefix/{index}", status, 200)


def fork(host, tokens, revision):
    """Execute an alternative on a disposable H4 database and compare every decision to the ledger."""
    with serve(host):
        actor, reader, _ = tokens
        advance(host, actor, revision)
        path = "/orders/sample/shipping"
        start, plan = PATHS[revision]
        require(f"fork/{revision}/start", request(host, reader, path), (200, view(start)))
        observed = []
        for index, ((operation, quantity), decision) in enumerate(zip(plan, expected(revision), strict=True)):
            label = f"fork/{revision}/{index}"
            status, reply = edit(host, actor, "sample", operation, quantity)
            require(label + "/status", status, 200 if decision["accepted"] else 409)
            if status == 200:
                require(label + "/reply", reply, decision["state"])
            code, state = request(host, reader, path)
            require(label + "/persisted", (code, state), (200, decision["state"]))
            observed.append(dict(accepted=status == 200, state=state))
        return observed


def payload(revision):
    """Serialize the requested alternatives independently of application types."""
    return [dict(operation=op, quantity=q) for op, q in PATHS[revision][1]]


def preview(host, token, revision, plan, key="sample"):
    """Send a typed plan and preserve non-success statuses for named checks."""
    args = ["curl", "-qsS", "--max-time", "8", "-w", "\\n%{http_code}", "-H", "Content-Type: application/json"]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    path = f"http://127.0.0.1:5088/orders/{key}/revisions/{revision}/preview"
    raw = command(host, *args, "-d", json.dumps(plan), path).stdout
    body, code = raw.rsplit("\n", 1)
    return int(code), json.loads(body) if code == "200" else None


def check_plans(host, tokens, forks):
    """Check access, shape, boundaries and restart-independent preview results."""
    _, reader, bot = tokens
    for key in ("sample", "missing"):
        for identity, code in ((None, 401), (bot, 403)):
            require(f"access/{key}/{code}", preview(host, identity, 5, payload(5), key)[0], code)
    for key, revision in (("missing", 0), ("sample", -1), ("sample", 14)):
        require(f"absent/{key}/{revision}", preview(host, reader, revision, payload(5), key)[0], 404)
    for index, invalid in enumerate([[], payload(5) + payload(12), [None], [{}],
                                     [dict(operation="cancel", quantity=1)],
                                     payload(12) + [dict(operation=SHIP, quantity=0)],
                                     [dict(operation=GRANT, quantity=-1)]]):
        require(f"invalid/{index}", preview(host, reader, 5, invalid)[0], 400)
    traces = {}
    for revision in [5, 0, 7, 8, 9, 10, 11, 12, 13, 5]:
        reply = preview(host, reader, revision, payload(revision))
        require(f"preview/{revision}", reply, (200, expected(revision)))
        traces[revision] = reply[1]
        if revision >= 5:
            require(f"parity/{revision}", reply, (200, forks[revision]))
    return traces
