"""I1 product checks. Expected balances, identities and effects are independent of the host model."""

from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import quote

from activity_checks import request, FIRST
from checks import require, check_history
from grade_release import command, serve

FIRST_ORDER = dict(externalId="ext-17", revision=1, sku="sample-stock", quantity=2)
STOCK = "/inventory/sample-stock"
SUBMIT = "http://127.0.0.1:5088/partner/submit-order"


def submit(host, token, body, *, lose=False):
    """Send untrusted metadata. Only a witnessed disconnect qualifies as a withheld receipt."""
    args = ["curl", "-q", "-sS", "--max-time", "10", "-w", "\n%{http_code}",
            "-H", "Content-Type: application/json", "-H", "X-Actor: forged", "-H", "X-Source: forged",
            "-d", json.dumps(dict(body, actor="forged", partner="forged", changeId="forged"))]
    if token:
        args.extend(["-H", "Authorization: Bearer " + token])
    if lose:
        args.extend(["-H", "X-Fixture-Lose: yes"])
    response = command(host, *args, SUBMIT, check=not lose)
    if lose:
        if response.returncode not in (52, 56) or response.stdout != "\n000":
            raise RuntimeError("Expected a dropped response with no bytes received")
        return None
    raw, code = response.stdout.rsplit("\n", 1)
    return int(code), json.loads(raw) if code == "200" else None


def receipt(label, body, partner):
    """Bind only the server-generated local ID. Require the exact public receipt."""
    key = body.get("orderId") if isinstance(body, dict) else None
    require(label + "/id", isinstance(key, str) and bool(key.strip()), True)
    require(label + "/receipt", body, dict(orderId=key, partner=partner, externalId="ext-17", revision=1))
    return "/orders/" + quote(key, safe="")


def verify_order(host, token, path, original, quantity, available, *, packed=False):
    """Inspect the public order, reservation, activity source and historical opening independently."""
    key = original["orderId"]
    status = "Packed" if packed else "Submitted"
    require(path + "/origin", request(host, token, path + "/origin"), (200, original))
    require(path + "/shipping", request(host, token, path + "/shipping"),
            (200, dict(id=key, status=status, held=False, remaining=quantity, released=0)))
    opening = dict(status="Submitted", held=False, remaining=quantity, released=0, cancelled=0)
    edits = [(dict(opening, status=status), "Status Submitted → Packed")] if packed else []
    check_history(path, request(host, token, path + "/history"), key, opening, edits)
    code, details = request(host, token, path + "/details")
    require(path + "/details", code, 200)
    rows = details.get("reservations", [])
    require(path + "/reservation-count", len(rows), 1)
    require(path + "/reservation", (rows[0]["sku"], rows[0]["quantity"], rows[0]["availableStock"]),
            ("sample-stock", quantity, available))
    if not packed:
        require(path + "/activity", request(host, token, path + "/activity"), (200, []))


def activity(host, operator, path, actor, source, operation, summary, prior):
    """Capture the opaque action ID, then check the complete activity against known events."""
    code, rows = request(host, operator, path + "/activity")
    require(path + "/activity-status", code, 200)
    require(path + "/activity-count", len(rows), len(prior) + 1)
    change = (rows[-1].get("attribution") or {}).get("changeId")
    require(path + "/change", isinstance(change, str) and bool(change.strip()) and change != "forged", True)
    action = dict(actor=actor, source=source, operation=operation, changeId=change)
    prior.append(dict(summary=summary, attribution=action))
    require(path + "/attribution", rows, prior)
    return change


def exercise(host, tokens, interrupt, versions, counts):
    """Drive a commit abort, a lost acknowledgement, conflicting retries and a second partner."""
    operator, _, bot, a, b = tokens
    stock = []
    local = []
    with serve(host):
        before = versions()
        opening = counts()
        for token, expected in ((None, 401), ("wrong", 401), (operator, 403), (bot, 403)):
            require("credentials/" + str(expected), submit(host, token, FIRST_ORDER)[0], expected)
        for path, status in (("/orders/sample/origin", 404), ("/orders/missing/origin", 404)):
            require(path, request(host, operator, path)[0], status)
        for field, value, status in (("revision", 2, 400), ("quantity", 0, 400), ("externalId", " ", 400),
                                     ("sku", "unknown", 409), ("quantity", 8, 409)):
            require("reject/" + field, submit(host, a, {**FIRST_ORDER, field: value})[0], status)
        require("reject/no-writes", versions(), before)
        with interrupt():
            require("abort/response", 500 <= submit(host, a, FIRST_ORDER)[0] < 600, True)
        require("abort/rollback", versions(), before)
        submit(host, a, FIRST_ORDER, lose=True)
        # A relay sees the receipt. A fresh client below has only the original submission.
        original = json.loads(command(host, "cat", "/tmp/withheld.json").stdout)
        path = receipt("lost", original, "partner-a")
        require("lost/effects", counts(), (opening[0] + 1, opening[1] + 1, 5))
        verify_order(host, operator, path, original, 2, 5)
        first = activity(host, operator, STOCK, "partner-a", "partner", "submit-order", "Available 7 → 5", stock)
        committed = versions()

    with serve(host):
        require("restart/replay", submit(host, a, FIRST_ORDER), (200, original))
        for change in (dict(quantity=1), dict(sku="widget")):
            require("restart/conflict", submit(host, a, FIRST_ORDER | change)[0], 409)
        for token, status in ((None, 401), (a, 403), (bot, 403)):
            require("origin/access", request(host, token, path + "/origin")[0], status)
        require("partner/edit", request(host, a, path + "/pack", post=True)[0], 403)
        require("partner/read", request(host, a, path + "/activity")[0], 403)
        require("restart/no-writes", versions(), committed)
        require("local/pack", request(host, operator, path + "/pack", post=True)[0], 200)
        second = activity(host, operator, path, "operator-a", "console", "pack", "Status Submitted → Packed", local)
        packed = versions()
        require("local/replay", submit(host, a, FIRST_ORDER), (200, original))
        require("local/no-writes", versions(), packed)

        # Both sources intentionally use exactly the same ID, revision and content.
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(submit, host, b, FIRST_ORDER) for _ in range(4)]
            replies = [future.result() for future in futures]
        require("partner-b/status", [code for code, _ in replies], [200] * 4)
        other = replies[0][1]
        require("partner-b/distinct", other["orderId"] != original["orderId"], True)
        other_path = receipt("partner-b", other, "partner-b")
        require("partner-b/repeated", replies, [(200, other)] * 4)
        third = activity(host, operator, STOCK, "partner-b", "partner", "submit-order", "Available 5 → 3", stock)
        require("audit/distinct", len({first, second, third}), 3)
        require("partners/effects", counts(), (opening[0] + 2, opening[1] + 2, 3))
        settled = versions()

    with serve(host):
        for token, expected in ((a, original), (b, other)):
            require("final/replay", submit(host, token, FIRST_ORDER), (200, expected))
        verify_order(host, operator, path, original, 2, 3, packed=True)
        verify_order(host, operator, other_path, other, 2, 3)
        require("final/stock", request(host, operator, STOCK)[1]["available"], 3)
        require("final/audit", request(host, operator, STOCK + "/activity"), (200, stock))
        require("final/local", request(host, operator, path + "/activity"), (200, local))
        require("final/inherited", request(host, operator, "/orders/sample/activity"),
                (200, [dict(summary=FIRST, attribution=None)]))
        require("final/no-writes", versions(), settled)
    return dict(kind="passed", abortWitnessed=True, lostReply=True, restarts=2, secondPartnerRequests=len(replies),
                newOrders=2, reservations=2, available=[opening[2], 5, 3], partnerDebits=len(stock), localEdits=len(local))
