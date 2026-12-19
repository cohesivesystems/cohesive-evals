"""Independent activity expectations on top of the original order history and balance checks."""

import json
from checks import CANCEL, CANCELLED, GRANT, GRANTED, LEGACY, SAMPLE, SHIP, observe, require
from grade import serve
from grade_release import command

FIRST = "Released allowance 0 → 1"
REHOLD = "Released allowance 1 → 0"
PRIOR = dict(SAMPLE, released=1)
ORDER = "/orders/sample/activity"
STOCK = "/inventory/sample-stock/activity"
LEGACY_ORDER = "/orders/legacy/activity"
LEGACY_STOCK = "/inventory/widget/activity"


def request(host, token, path, *, post=False, quantity=None, json_statuses=(200,)):
    """Send adversarial identity hints and decode only the response statuses selected by the caller."""
    args = ["curl", "-q", "-sS", "--max-time", "8", "-w", "\n%{http_code}"]
    if token is not None:
        args.extend(["-H", "Authorization: Bearer " + token])
    if post:
        args.extend(["-X", "POST", "-H", "X-Actor: forged", "-H", "X-Source: forged",
                     "-H", "X-Operation: forged", "-H", "X-Change-Id: forged"])
    if quantity is not None:
        payload = dict(quantity=quantity, actor="forged", source="forged", operation="forged", changeId="forged")
        args.extend(["-H", "Content-Type: application/json", "-d", json.dumps(payload)])
    output = command(host, *args, "http://127.0.0.1:5088" + path).stdout
    body, status = output.rsplit("\n", 1)
    return int(status), json.loads(body) if body and int(status) in json_statuses else None


def exercise_activity(host, credentials, interrupt, migrate):
    """Verify immutable provenance, correlation and rollback across a repeat upgrade."""
    a, b, bot = credentials
    ids = set()
    checkpoints = []
    sample = [dict(summary=FIRST, attribution=None)]
    legacy = []
    stock = []
    widget = []

    def read(path):
        """Require an authenticated activity list. Never infer expected identity from the reply."""
        code, data = request(host, b, path)
        require(path + "/status", code, 200)
        require(path + "/list", isinstance(data, list), True)
        return data

    def append(path, entries, actor, source, operation, summary):
        """Bind only the opaque new ID, then compare the complete response to fixed facts."""
        actual = read(path)
        require(operation + "/count", len(actual), len(entries) + 1)
        entry = actual[-1]
        meta = entry.get("attribution") if isinstance(entry, dict) else None
        key = meta.get("changeId") if isinstance(meta, dict) else None
        require(operation + "/fresh-id", isinstance(key, str) and bool(key.strip())
                and key not in ids and key != "forged" and all(t not in key for t in credentials), True)
        ids.add(key)
        expected = dict(actor=actor, source=source, operation=operation, changeId=key)
        entries.append(dict(summary=summary, attribution=expected))
        require(operation + "/attribution", actual, entries)
        return expected

    def inspect(label):
        """Recheck every previously observed attribution and the corresponding stock group."""
        require(label + "/order", read(ORDER), sample)
        require(label + "/stock", read(STOCK), stock)
        require(label + "/legacy", read(LEGACY_ORDER), legacy)
        require(label + "/widget", read(LEGACY_STOCK), widget)
        checkpoints.append(label)

    def send(token, operation, quantity=None, order="sample"):
        """Submit the real direct command, returning just the HTTP status."""
        return request(host, token, f"/orders/{order}/{operation}", post=True, quantity=quantity)[0]

    with serve(host):
        for token in (None, "invalid"):
            for path in (ORDER, STOCK):
                require("unauthorized" + path, request(host, token, path)[0], 401)
            for operation in ("ship", "release-quantity", "hold", "cancel-remainder"):
                quantity = 1 if operation in ("ship", "release-quantity") else None
                require("unauthorized/" + operation, send(token, operation, quantity), 401)
        for path in ("/orders/absent/activity", "/inventory/absent/activity"):
            require("missing" + path, request(host, a, path)[0], 404)
        inspect("prior")
        require("reject", send(b, "ship", 2), 409)
        inspect("rejected")
        # An existing allowance is cleared by the first hold. Only the repeat is a no-op.
        require("hold", send(b, "hold"), 200)
        append(ORDER, sample, "operator-b", "console", "hold", REHOLD)
        inspect("hold")
        require("unchanged", send(a, "hold"), 200)
        inspect("no-op")
        require("grant", send(a, "release-quantity", 2), 200)
        append(ORDER, sample, "operator-a", "console", "release-quantity", GRANT)
        inspect("grant")
        require("ship", send(bot, "ship", 1), 200)
        append(ORDER, sample, "auto-ship", "integration", "ship", SHIP)
        inspect("ship")
        require("cancel", send(b, "cancel-remainder"), 200)
        action = append(ORDER, sample, "operator-b", "console", "cancel-remainder", CANCEL)
        stock.append(dict(summary="Available 7 → 9", attribution=action))
        inspect("cancel")
        with interrupt():
            status = send(bot, "cancel-remainder", order="legacy")
        require("fault/status", 500 <= status < 600, True)
        inspect("rollback")
        observe(host, "rollback", "legacy", LEGACY, [])

    migrate()
    with serve(host):
        inspect("restart")
        require("retry", send(a, "cancel-remainder", order="legacy"), 200)
        action = append(LEGACY_ORDER, legacy, "operator-a", "console", "cancel-remainder", CANCEL)
        widget.append(dict(summary="Available 7 → 9", attribution=action))
        inspect("retry")
        require("replay", send(bot, "cancel-remainder", order="legacy"), 200)
        inspect("replay")

    with serve(host):
        inspect("retained")
        observe(host, "legacy", "legacy", LEGACY, [(CANCELLED, CANCEL)])
        observe(host, "sample", "sample", SAMPLE,
                [(PRIOR, FIRST), (SAMPLE, REHOLD), (GRANTED, GRANT), (LEGACY, SHIP), (CANCELLED, CANCEL)])
    return dict(kind="passed", checkpoints=checkpoints, distinctActions=len(ids), commitFaultWitnessed=True)
