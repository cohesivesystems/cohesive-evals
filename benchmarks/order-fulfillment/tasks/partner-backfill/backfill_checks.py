"""Independent I3 observations over the two source traces and an upgraded warehouse."""

import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import quote

# Keep the I2 source and expectations sealed. Its stock trajectory fits the first four gates.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-updates"))
import update_checks as prior
from grade_release import command
from intake_checks import request, require, STOCK, verify_order


def fixture(provider, *args):
    """Run a bounded control operation in the provider, which has no application workspace."""
    return subprocess.check_output(["docker", "exec", provider, *args], text=True, timeout=5)


def trace(provider):
    """Read completed lines from the private fixture. A failed channel is a setup error."""
    raw = fixture(provider, "sh", "-ec", "if test -f /tmp/trace; then cat /tmp/trace; fi")
    return [json.loads(line) for line in raw.splitlines(keepends=True) if line.endswith("\n")]


def await_event(host, provider, label, event, count=1, gate=None):
    """Wait for a provider witness. Only a responsive host may fail a progress deadline."""
    if gate:
        fixture(provider, "touch", "/tmp/" + gate)
    deadline = time.monotonic() + 15
    while True:
        rows = trace(provider)
        if any(row[2] == "timeout" for row in rows):
            raise RuntimeError("Archive fixture timed out")
        if rows.count(event) >= count:
            return rows
        if time.monotonic() >= deadline:
            for url in ("8585/ready", "5088/orders/legacy/shipping"):
                command(host, "curl", "-fsS", "--max-time", "3", "http://127.0.0.1:" + url)
            require(label, rows.count(event) >= count, True)
        time.sleep(.12)


def check_trace(rows):
    """Verify the observed interleaving, one bounded archive scan and continued live polls."""
    archive = [row[1:] for row in rows if row[0] == "archive"]
    require("archive/finite", archive, [[0, "page"], [1, "waiting"], [1, "page"],
                                       [2, "waiting"], [2, "page"], [3, "idle"]])
    start = rows.index(["archive", 1, "waiting"])
    end = rows.index(["archive", 1, "page"])
    live = [row[1] for row in rows if row[0] == "live" and row[2] == "page"]
    require("live/pages", live, [0, 1])
    require("live/during", [event[1] for event in rows[start:end] if event[2] == "page"], [0, 1])
    final = rows.index(["archive", 3, "idle"])
    require("live/after", rows[final + 1:].count(["live", 2, "idle"]) >= 3, True)


def retained(host, operator, ids):
    """Snapshot already verified order fields which must stay fixed when the final order arrives."""
    return {key: [request(host, operator, "/orders/" + quote(key, safe="") + suffix)
                  for suffix in ("/origin", "/shipping", "/history", "/activity")]
            for key in ids.values()}


def check_tail(host, db, layout, operator, baseline, ids, stock, earlier):
    """Require one more attributed opening and reservation after processing the obsolete copy."""
    before, reservations = baseline
    orders, total, available = prior.qualify_intake.counts(db, layout)
    require("tail/effects", [orders - len(before), total - reservations, available], [5, 5, 1])
    keys = prior.order_keys(db, layout)
    existing = before | set(ids.values())
    require("tail/keys", existing <= keys and len(keys - existing) == 1, True)
    key, = keys - existing
    origin = dict(orderId=key, partner="partner-a", externalId="ext-20", revision=1)
    verify_order(host, operator, "/orders/" + quote(key, safe=""), origin, 1, 1)
    require("tail/preserved", retained(host, operator, ids), earlier)
    for source, order_id in ids.items():
        status, details = request(host, operator, "/orders/" + quote(order_id, safe="") + "/details")
        require("tail/status", status, 200)
        quantity = 2 if source == prior.B else 1
        require("tail/reservations", [[r.get(k) for k in ("sku", "quantity", "availableStock")]
                                      for r in details.get("reservations", [])], [["sample-stock", quantity, 1]])
    status, rows = request(host, operator, STOCK + "/activity")
    require("tail/stock", (status, rows[:-1]), (200, stock))
    change = (rows[-1].get("attribution") or {}).get("changeId")
    used = [entry["attribution"]["changeId"] for entry in stock]
    require("tail/unique", isinstance(change, str) and bool(change.strip()) and change not in used + ["forged"], True)
    require("tail/actor", rows[-1], dict(summary="Available 2 → 1", attribution=dict(
        actor="partner-a", source="partner", operation="submit-order", changeId=change)))


def exercise(host, db, layout, provider, tokens, seeded):
    """Advance only private fixture gates. Read each committed effect before releasing the next gate."""
    baseline, original, (ids, stock) = seeded
    operator = tokens["ACTIVITY_A"]
    overlap, increase, _, decrease = prior.STEPS
    await_event(host, provider, "archive/started", ["archive", 1, "waiting"])
    ids, stock = prior.observe(host, db, layout, operator, baseline, overlap, ids, stock)
    for index, step in enumerate((increase, decrease)):
        await_event(host, provider, step.name + "/live", ["live", index + 1, "idle"], 2, f"live-{index}")
        ids, stock = prior.observe(host, db, layout, operator, baseline, step, ids, stock)
        prior.check_push(host, tokens["partner_a"], original)

    # The held page contains revision 2. The live stream has committed revision 3.
    versions = prior.business_versions(db, layout)
    await_event(host, provider, "archive/resume", ["archive", 2, "waiting"], gate="archive-1")
    require("stale/no-writes", prior.business_versions(db, layout), versions)
    ids, stock = prior.observe(host, db, layout, operator, baseline, decrease, ids, stock)
    earlier = retained(host, operator, ids)
    rows = await_event(host, provider, "archive/drain", ["archive", 3, "idle"], gate="archive-2")
    idle = ["live", 2, "idle"]
    rows = await_event(host, provider, "live/after", idle, rows.count(idle) + 3)
    check_trace(rows)
    check_tail(host, db, layout, operator, baseline, ids, stock, earlier)
    prior.check_push(host, tokens["partner_a"], original)
    return [row for row in rows if row[0] == "archive" or row[2] == "page"]
