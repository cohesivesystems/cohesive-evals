"""Literal C5 scenarios and independent assertions over customer and provider evidence."""

from dataclasses import dataclass, replace
from pathlib import Path
import json
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_c4 as c4
from delivery_checks import require, settle
from qualify_c4 import c2, c3, prior

GATEWAY = "http://127.0.0.1:8588/"
trace = prior.first.trace
fixture = prior.first.fixture


@dataclass(frozen=True)
class Case:
    """One isolated transfer with the expected provider steps in commit order."""

    profile: str = "base"
    provider: str = "harbor"
    hold: str = ""
    mode: str = "normal"
    actions: tuple = ("reserve", "release")
    terminal: str = "Transferred"


CASES = {
    "reserve-lost": Case(hold="reserve"),
    "release-lost": Case(hold="release"),
    "undo-lost": Case(hold="undo", mode="compensate", actions=("reserve", "release", "undo"),
                      terminal="Compensated"),
    "declined": Case(mode="decline", actions=("reserve",), terminal="Declined"),
    "preferred": Case(profile="preferred", provider="delta"),
    "quiet": Case(profile="quiet"),
    "unroutable": Case(profile="split", actions=()),
}
WAITING = {"reserve": "Reserving", "release": "Releasing", "undo": "Compensating"}


def ledger(case, order, rows, event=None, *, pending=False):
    """Require exact keys, receipt chaining and physical stock after each provider commit."""
    posts = [r for r in rows if r["action"] != "lookup"]
    if not case.actions:
        require("untouched", rows, [])
        return None
    require("submitted", bool(posts), True)
    require("reserve-first", posts[0]["action"], "reserve")
    event = event or posts[0]["key"].removesuffix("-reserve")
    require("identity", bool(event), True)
    expected = case.actions[:case.actions.index(case.hold) + 1] if pending else case.actions
    require("sequence", [r["action"] for r in posts if r["fresh"]], list(expected))
    ticket = posts[0]["receipt"]
    if case.mode == "decline":
        require("declined", ticket, "Refused")
    else:
        require("confirmed", isinstance(ticket, str) and ticket.startswith("ticket-"), True)
    for row in rows:
        action = row["action"]
        if action == "lookup":
            require("lookup", row["key"] in [event + "-" + step for step in expected], True)
            continue
        require("verb", action in expected, True)
        require("key", row["key"], event + "-" + action)
        require("input", row["body"], dict(orderId=order, provider=case.provider, quantity=1,
                reference="" if action == "reserve" else ticket, **{"from": "west", "to": "east"}))
        response = {"reserve": ticket, "release": "Refused" if case.mode == "compensate" else "Released",
                    "undo": "Undone"}[action]
        require("receipt", row["receipt"], response)
        holds = {"west": "original"}
        if ticket != "Refused" and action != "undo":
            holds["east"] = ticket
        if response == "Released":
            del holds["west"]
        require("holds", row["stock"], {order: holds})
    if case.hold:
        require("fault-reached", any(r["action"] == case.hold and r["held"] for r in posts), True)
    return event


def wait_status(host, actor, path, expected):
    """Wait for a named state without interpreting application errors as lack of progress."""
    until = time.monotonic() + 18
    while True:
        code, body = prior.request(host, actor, path)
        if code == 200 and body.get("status") == expected:
            return body
        if code not in (200, 404) or time.monotonic() >= until:
            require("transfer/status", (code, body), (200, expected))
        time.sleep(.12)


def check(app, db, customer, gateway, arm, keys, label):
    """Exercise real assignments, provider faults, abrupt replacement and retained status."""
    host, runtime, tokens = app
    order = keys[prior.i8.POST]
    actor = tokens[prior.B]
    path = c2.i7.oracle.path(order) + "/warehouse"
    status = path + "/transfer"
    current = 10 if label == "owner" else 9
    case = CASES.get(label, Case(actions=()))
    fixture(gateway, "sh", "-ec", "echo " + case.mode + " >/tmp/config")
    if case.hold:
        fixture(gateway, "sh", "-ec", "echo " + case.hold + " >/tmp/hold")

    def running(profile):
        """Restart only the application with trusted settings, keeping both receivers alive."""
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(c3.policy(profile)), *runtime.program)
        return c2.running(host, replace(runtime, program=args), current)

    def inspect(expected, event):
        """Verify the disclosed transfer and reject leaked provider receipts."""
        outcome = wait_status(host, actor, status, expected)
        require("disclosure", outcome, dict(status=expected, provider=case.provider, quantity=1,
                eventId=event, **{"from": "west", "to": "east"}))
        return outcome

    result = {}
    with running(case.profile):
        for token, code in [(None, 401), (tokens["partner_b"], 403), (actor, 404)]:
            require("access", prior.request(host, token, status)[0], code)
        item = prior.Case(current, 7, prior.B)
        c3.compare("forecast", prior.request(host, actor, c3.route(order, 7)),
                   c3.expected(order, item, case.profile))
        require("preview/silent", trace(gateway), [])
        if label == "abort":
            result["abort"] = c4.abort(app, db, customer, arm, keys, path)
        else:
            require("assign", c2.c1.assign(host, actor, path, "east"), 409 if label == "unroutable" else 204)
        if case.hold:
            deadline = time.monotonic() + 18
            rows = trace(gateway)
            while not any(r.get("held") for r in rows) and time.monotonic() < deadline:
                time.sleep(.12)
                rows = trace(gateway)
            event = ledger(case, order, rows, pending=True)
            result["pending"] = inspect(WAITING[case.hold], event)
            c4.interrupt(host)
        elif case.actions:
            wait_status(host, actor, status, case.terminal)
    if case.hold:
        fixture(gateway, "unlink", "/tmp/hold")
    with running("preferred" if case.profile != "preferred" else "base"):
        if case.actions:
            outcome = wait_status(host, actor, status, case.terminal)
            audience = c3.OUTCOMES[case.profile, 9, 7][2]
            calls = settle(label, customer, order, [("west", "east", audience)])
            event = ledger(case, order, trace(gateway), calls[0]["key"] if calls else None)
            result["decision"] = inspect(case.terminal, event)
            require("steady", result["decision"], outcome)
            require("replay", c2.c1.assign(host, actor, path, "east"), 204)
            require("access/after", prior.request(host, tokens["partner_b"], status)[0], 403)
        else:
            require("absent", prior.request(host, actor, status)[0], 404)
            settle(label, customer, order, [])
        result["attempts"] = trace(gateway)
        ledger(case, order, result["attempts"])
    with running(case.profile):
        if case.actions:
            require("retained", prior.request(host, actor, status), (200, result["decision"]))
        time.sleep(.65)
        require("settled", trace(gateway), result["attempts"])
    return result
