"""Grade carton isolation, recovery and corrections from public reads and database witnesses."""

from pathlib import Path
import sys
import time
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-formats"))
import format_checks as formats
from grade_release import command, serve
from intake_checks import check_history, request, require, STOCK, verify_order

recovery = formats.recovery
trace = formats.checks.trace
intake = formats.intake
prior = formats.prior
A, B = formats.A, formats.B
# Fixed unit balances and owners. The source fixture is never imported by the oracle.
BALANCES = (7, 5, 3, 4, 3, 2, 0)
ISSUES = ((17, 3), (19, 1), (18, 2))


def await_idle(host, provider, label, index, start=0, gate=None):
    """Wait for two new polls at the specified position. Separate fixture death from stalling."""
    if gate is not None:
        formats.checks.fixture(provider, "touch", f"/tmp/cartons-{gate}")
    deadline = time.monotonic() + 15
    while True:
        rows = trace(provider)[start:]
        if rows.count(["cartons", index, "idle"]) >= 2:
            return rows
        if time.monotonic() >= deadline:
            for route in ("8586/ready", "5088/orders/legacy/shipping"):
                command(host, "curl", "-fsS", "--max-time", "3", "http://127.0.0.1:" + route)
            require(label + "/progress", False, True)
        time.sleep(.12)


def issue(number, revision, resolved=False):
    """The public receipt contains a trusted identity, stable reason and resolution only."""
    return dict(partner=B, externalId=f"ext-{number}", revision=revision, reason="InvalidPack", resolved=resolved)


def review(label, read, count, resolved):
    """Check exact identities, independent revisions, visibility and absence of spurious issues."""
    for index, (number, revision) in enumerate(ISSUES):
        expected = (200, issue(number, revision, index == 0 and resolved)) if index < count else (404, None)
        require(f"{label}/issue-{number}", read(B, number, revision), expected)
    for partner, number, revision in ((A, 17, 3), (B, 17, 2), (B, 20, 1)):
        require(label + "/other", read(partner, number, revision), (404, None))


def activity(label, rows, prefix, count):
    """Verify every stock movement and return its change ID for correlation."""
    require(label + "/count", len(rows), count)
    require(label + "/prefix", rows[:len(prefix)], prefix)
    seen = []
    for i, row in enumerate(rows):
        change = (row.get("attribution") or {}).get("changeId")
        require(label + "/unique", isinstance(change, str) and bool(change) and change not in seen + ["forged"], True)
        seen.append(change)
        action = "amend-order" if i in (2, 5) else "submit-order"
        attribution = dict(actor=A if i == 0 else B, source="partner", operation=action, changeId=change)
        require(label + "/movement", row,
                dict(summary=f"Available {BALANCES[i]} → {BALANCES[i + 1]}", attribution=attribution))
    return seen


def observe(host, db, layout, tokens, seed, label, mixed=True, corrected=False):
    """Check neighbors, the held revision, opening receipts, immutable histories and stock."""
    (before, reservations), _, (known, prefix) = seed
    operator = tokens["ACTIVITY_A"]
    count = 6 if corrected else 5 if mixed else 3
    available = BALANCES[count]
    size = 4 if mixed else 2
    require(label + "/balance", intake.counts(db, layout), (len(before) + size, reservations + size, available))
    keys = prior.order_keys(db, layout)
    require(label + "/preserved", before | set(known.values()) <= keys, True)
    status, rows = request(host, operator, STOCK + "/activity")
    require(label + "/activity", status, 200)
    changes = activity(label, rows, prefix, count)
    identities = {}
    for key in sorted(keys - before):
        path = "/orders/" + quote(key, safe="")
        status, origin = request(host, operator, path + "/origin")
        require(label + "/origin", status, 200)
        owner, external = origin.get("partner"), origin.get("externalId")
        identities[owner, external] = key
        if (owner, external) != prior.B:
            units = 2 if owner == A else 1
            receipt = dict(partner=owner, externalId=external, orderId=key, revision=1)
            verify_order(host, operator, path, receipt, units, available)
            continue
        quantity = 3 if corrected else 1
        require(label + "/revision", origin, dict(orderId=key, partner=B, externalId="ext-17",
                                                revision=3 if corrected else 2))
        opening = dict(status="Submitted", held=False, remaining=2, released=0, cancelled=0)
        edits = [(dict(opening, remaining=1), "Remaining 2 → 1")]
        if corrected:
            edits.append((dict(opening, remaining=3), "Remaining 1 → 3"))
        check_history(label, request(host, operator, path + "/history"), key, opening, edits)
        actions = [dict(summary=summary, attribution=dict(actor=B, source="partner", operation="amend-order",
                                                          changeId=changes[index]))
                   for (_, summary), index in zip(edits, (2, 5))]
        require(label + "/correlation", request(host, operator, path + "/activity"), (200, actions))
        require(label + "/quantity", request(host, operator, path + "/shipping"),
                (200, dict(id=key, held=False, remaining=quantity, released=0, status="Submitted")))
        status, details = request(host, operator, path + "/details")
        require(label + "/details", status, 200)
        require(label + "/reservation", [(r["sku"], r["quantity"], r["availableStock"])
                                          for r in details["reservations"]], [("sample-stock", quantity, available)])
    expected = {prior.A, prior.B}
    if mixed:
        expected.update(((B, "ext-18"), (B, "ext-20")))
    require(label + "/sources", set(identities) == expected and known.items() <= identities.items(), True)
    prior.check_push(host, tokens["partner_b"], dict(orderId=known[prior.B], partner=B, externalId="ext-17", revision=1))
    return seed[0], seed[1], (identities, rows)


def exercise(host, db, layout, progress_table, provider, tokens, seed):
    """Force loss after correction commit but before progress, then repeat both correct and invalid data."""
    def read(partner, number, revision, token="ACTIVITY_A"):
        """Issue lookups pass only an opaque credential to the application."""
        return request(host, tokens.get(token), f"/partners/{partner}/issues/ext-{number}/{revision}")

    def versions():
        """Include physical rewrites invisible to final balances."""
        return prior.business_versions(db, layout)

    with serve(host):
        rows = await_idle(host, provider, "upgrade", 1)
        formats.check_source("upgrade", rows, "cartons", 1, 0)
        review("upgrade", read, 0, False)
        await_idle(host, provider, "mixed", 2, gate=1)
        review("mixed", read, 2, False)
        for who, status in ((None, 401), ("partner_a", 403), ("partner_b", 403), ("ACTIVITY_Bot", 403)):
            require("access/" + str(who), read(B, 17, 3, who)[0], status)
        seed = observe(host, db, layout, tokens, seed, "mixed")
        committed = versions()
        await_idle(host, provider, "invalid", 3, gate=2)
        require("invalid/no-writes", versions(), committed)
        review("invalid", read, 3, False)
        recovery.stop(host)
    first = trace(provider)
    formats.check_source("first", first, "cartons", 1, 2)

    with serve(host):
        rows = await_idle(host, provider, "restart", 3, len(first))
        formats.check_source("restart", rows, "cartons", 3, 0)
        review("restart", read, 3, False)
        require("restart/no-writes", versions(), committed)
        with recovery.interrupt(db, progress_table, "TRUE"):
            formats.checks.fixture(provider, "touch", "/tmp/cartons-3")
            recovery.wait_for_commit(db)
            review("corrected", read, 3, True)
            seed = observe(host, db, layout, tokens, seed, "corrected", corrected=True)
            committed = versions()
            recovery.stop(host)
    second = trace(provider)
    attempts = [r for r in second[len(first):] if r[2] != "idle"]
    require("correction/unacknowledged", attempts, [["cartons", 3, "page"]])
    with serve(host):
        rows = await_idle(host, provider, "retry", 4, len(second))
        formats.check_source("retry", rows, "cartons", 3, 1)
        require("retry/no-writes", versions(), committed)
        review("retry", read, 3, True)
        rows = await_idle(host, provider, "repeat", 5, len(second), gate=4)
        formats.check_source("repeat", rows, "cartons", 3, 2)
        require("repeat/no-writes", versions(), committed)
        review("repeat", read, 3, True)
        observe(host, db, layout, tokens, seed, "repeat", corrected=True)
    return dict(kills=2, pages=[row[1] for row in trace(provider) if row[2] == "page"],
                openIssues=2, resolvedIssues=1, available=0)
