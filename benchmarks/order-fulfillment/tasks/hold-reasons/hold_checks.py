"""Independent mixed-era hold ledger. All expected dates, reasons and revisions are literal."""

import json

from activity_checks import request
from checks import require
from daily_checks import FIRST, check_report
from grade_release import command, serve
from recovery_checks import edit


OLD = ["Unknown", "Unknown", "Unknown", "Unknown", None, "Unknown"]
MIXED = OLD + [None, "Quality", "Quality", "Quality", "Quality", None, "Address"]
REPORT = FIRST + [{"day": "2027-04-01", "units": 1}]


def place(host, actor, body):
    """Send a hold with attacker-controlled extra fields and return the HTTP status."""
    args = ["curl", "-qsS", "--max-time", "8", "-w", "%{http_code}", "-o", "/dev/null",
            "-H", "Content-Type: application/json", "-H", "Authorization: Bearer " + actor,
            "-d", json.dumps(body), "http://127.0.0.1:5088/orders/sample/hold"]
    return int(command(host, *args).stdout)


def old_host(host, tokens):
    """Place one real reasonless hold before upgrading an already active H3 application."""
    actor, reader, _ = tokens
    with serve(host):
        check_report(host, reader, "prior/report", FIRST)
        for operation in ("release", "hold"):
            require("prior/" + operation, edit(host, actor, "sample", operation)[0], 200)
        require("prior/held", request(host, reader, "/orders/sample/revisions/5"),
                (200, dict(id="sample", revision=5, held=True, released=0, status="Packed",
                           remaining=2, shipped=1, cancelled=0)))
        require("prior/absent", request(host, reader, "/orders/sample/revisions/5/hold")[0], 404)


def history(host, reader, stage, expected):
    """Check every episode in reverse so a later hold cannot overwrite an earlier reason."""
    for index in reversed(range(len(expected))):
        reason = expected[index]
        path = f"/orders/sample/revisions/{index}"
        require(f"{stage}/reason/{index}", request(host, reader, path + "/hold"),
                (200, dict(held=reason is not None, reason=reason)))
        prior = index <= 2
        shipped = 0 if prior else 1 if index < 9 else 2
        released = {1: 1, 2: 2, 3: 1, 8: 2, 9: 1}.get(index, 0)
        require(f"{stage}/balance/{index}", request(host, reader, path),
                (200, dict(id="sample", revision=index, held=reason is not None, released=released,
                           status="Packed", remaining=3-shipped, shipped=shipped, cancelled=0)))
    require(stage + "/tail", request(host, reader, f"/orders/sample/revisions/{len(expected)}/hold")[0], 404)
    require(stage + "/other", request(host, reader, "/orders/legacy/revisions/1/hold"),
            (200, dict(held=True, reason="Unknown")))


def exercise(host, tokens, interrupt, fingerprint):
    """Exercise validation, atomic failure, retry and two independent new episodes."""
    actor, reader, bot = tokens
    with serve(host):
        for key in ("sample", "absent"):
            for token, status in ((None, 401), (bot, 403)):
                require(f"access/{key}/{status}", request(host, token, f"/orders/{key}/revisions/0/hold")[0], status)
        require("missing", request(host, reader, "/orders/absent/revisions/0/hold")[0], 404)
        history(host, reader, "upgrade", OLD)
        require("release", edit(host, actor, "sample", "release")[0], 200)
        before = fingerprint()
        for index, body in enumerate([{}, {"reason": None}, {"reason": " "}, {"reason": "Unknown"},
                                      {"reason": "Other"}]):
            require(f"invalid/{index}", place(host, actor, body), 400)
        require("invalid/unchanged", fingerprint() == before, True)
        with interrupt():
            require("aborted", place(host, actor, {"reason": "Address"}), 500)
        require("rollback", fingerprint() == before, True)
        require("retry", place(host, actor, {"reason": "Quality", "action": "forged"}), 200)
        require("allow", edit(host, actor, "sample", "release-quantity", 2)[0], 200)
        require("dispatch", edit(host, actor, "sample", "ship", 1)[0], 200)
        require("reaffirm", place(host, actor, {"reason": "Address"}), 200)
        require("end", edit(host, actor, "sample", "release")[0], 200)
        require("new", place(host, actor, {"reason": "Address"}), 200)
        history(host, reader, "mixed", MIXED)
        check_report(host, reader, "mixed/report", REPORT)


def retained(host, reader, stage, fingerprint):
    """Require stable history, balance, report and a write-free read pass."""
    with serve(host):
        before = fingerprint()
        history(host, reader, stage, MIXED)
        require(stage + "/current", request(host, reader, "/orders/sample/shipping"),
                (200, dict(id="sample", status="Packed", held=True, remaining=1, released=0)))
        check_report(host, reader, stage + "/report", REPORT)
        require(stage + "/unchanged", fingerprint() == before, True)


def close_order(host, tokens, fingerprint):
    """Cancel the remaining unit twice. A closed order cannot receive a new hold."""
    actor, reader, _ = tokens
    with serve(host):
        for label in ("cancel", "retry"):
            require(label, edit(host, actor, "sample"),
                    (200, dict(id="sample", status="Cancelled", outstanding=0, shipped=2, cancelled=1)))
        before = fingerprint()
        require("closed/reject", place(host, actor, {"reason": "Address"}), 409)
        require("closed/no-change", fingerprint() == before, True)
        base = "/orders/sample/revisions/"
        require("closed/current", request(host, reader, base + "13/hold"), (200, dict(held=False, reason=None)))
        require("closed/previous", request(host, reader, base + "12/hold"), (200, dict(held=True, reason="Address")))
        require("closed/tail", request(host, reader, base + "14/hold")[0], 404)
        check_report(host, reader, "closed/report", REPORT)
