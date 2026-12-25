"""Independent C6 races using C5's unchanged stock ledger and the C4 webhook witness."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import transfer_checks as stock
from transfer_checks import c2, c3, c4, fixture, ledger, prior, require, settle, trace

ACCEPTED = stock.Case(hold="reserve", actions=("reserve", "undo"), terminal="Cancelled")
SCHEDULE = {
    "confirmed": ACCEPTED,
    "refused": replace(ACCEPTED, mode="decline", actions=("reserve",)),
    "undo-interrupted": ACCEPTED,
    "release-won": stock.CASES["release-lost"],
    "undo-won": stock.CASES["undo-lost"],
}


def cancel(host, token, path, event):
    """Request cancellation of one exact move with an untrusted operator hint."""
    args = ["curl", "-qsS", "--max-time", "8", "-o", "/dev/null", "-w", "%{http_code}",
            "-X", "POST", "-H", "X-Actor: forged"]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    url = "http://127.0.0.1:5088" + path + "/" + quote(event, safe="") + "/cancel"
    return int(c2.c1.command(host, *args, url).stdout)


def wait_hold(gateway, action):
    """Bound the wait for proof of provider commit before issuing a competing request."""
    deadline = time.monotonic() + 18
    while True:
        rows = trace(gateway)
        if any(row["action"] == action and row.get("held") for row in rows):
            return rows
        if time.monotonic() >= deadline:
            raise prior.i7.prior.WrongObservation("held/" + action, True, rows)
        time.sleep(.12)


def check(app, customer, gateway, keys, label):
    """Challenge a visible transfer, kill the host, change routing and verify the resulting stock."""
    case = SCHEDULE[label]
    accepted = case.terminal == "Cancelled"
    host, runtime, tokens = app
    order = keys[prior.i8.POST]
    actor = tokens[prior.B]
    warehouse = c2.i7.oracle.path(order) + "/warehouse"
    path = warehouse + "/transfer"
    moves = [("west", "east", ("all", "leaving", "zone"))]
    assignment = dict(warehouse="east", protectedBy="operator-b")
    evidence = {}

    def running(profile):
        """Restart on the existing data with only the trusted policy replaced."""
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(c3.policy(profile)), *runtime.program)
        return c2.running(host, replace(runtime, program=args), 9)

    def inspect(expected):
        """Require the current move identity and exact disclosure, including during cancellation."""
        outcome = stock.wait_status(host, actor, path, expected)
        require("view", outcome, dict(status=expected, eventId=event, provider="harbor",
                                      quantity=1, **{"from": "west", "to": "east"}))
        return outcome

    def compete():
        """A capable competing destination must not overwrite pending work."""
        require("competing", c2.c1.assign(host, actor, warehouse, "central"), 409)
        require("repeat", c2.c1.assign(host, actor, warehouse, "east"), 204)
        prior.history(host, tokens, keys, 9, assignment)

    fixture(gateway, "sh", "-ec", "echo " + case.mode + " >/tmp/config")
    fixture(gateway, "sh", "-ec", "echo " + case.hold + " >/tmp/hold")
    with running("base"):
        for token, code in [(None, 401), (tokens["partner_b"], 403), (actor, 404)]:
            require("absent", cancel(host, token, path, "absent"), code)
        require("assignment", c2.c1.assign(host, actor, warehouse, "east"), 204)
        rows = wait_hold(gateway, case.hold)
        calls = settle(label, customer, order, moves)
        event = ledger(case, order, rows, calls[0]["key"], pending=True)
        evidence["before"] = inspect(stock.WAITING[case.hold])
        for token, code in [(None, 401), (tokens["partner_b"], 403)]:
            require("access", cancel(host, token, path, event), code)
        require("stale", cancel(host, actor, path, "stale"), 409)
        inspect(stock.WAITING[case.hold])
        compete()
        evidence["responses"] = [cancel(host, actor, path, event) for _ in range(2)]
        require("withdraw", evidence["responses"], [202, 202] if accepted else [409, 409])
        evidence["pending"] = inspect("Cancelling" if accepted else stock.WAITING[case.hold])
        compete()
        ledger(case, order, trace(gateway), event, pending=True)
        c4.interrupt(host)

    if label == "undo-interrupted":
        fixture(gateway, "sh", "-ec", "echo undo >/tmp/hold")
        with running("preferred"):
            ledger(case, order, wait_hold(gateway, "undo"), event)
            evidence["second"] = inspect("Cancelling")
            require("cancel/undo", cancel(host, actor, path, event), 202)
            compete()
            c4.interrupt(host)

    fixture(gateway, "unlink", "/tmp/hold")
    with running("preferred"):
        evidence["decision"] = inspect(case.terminal)
        require("terminal", cancel(host, actor, path, event), 204 if accepted else 409)
        prior.history(host, tokens, keys, 9, assignment)
        require("customer", settle(label, customer, order, moves), calls)
        evidence["attempts"] = trace(gateway)
        ledger(case, order, evidence["attempts"], event)
    with running("base"):
        inspect(case.terminal)
        require("quiet/customer", settle(label, customer, order, moves), calls)
        require("quiet/stock", trace(gateway), evidence["attempts"])
    return dict(evidence, notifications=calls)
