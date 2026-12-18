"""Compare the timeline and public balances to fixed observations from two synthetic orders."""
import json

from grade import WrongObservation, get, http, serve
from grade_release import command
from rollback import scalar, sql

# Values are deliberately fixed independently of any application, provider or history response.
LEGACY = dict(status="Packed", held=True, remaining=2, released=1, cancelled=0)
SAMPLE = dict(status="Packed", held=True, remaining=3, released=0, cancelled=0)
GRANTED = dict(SAMPLE, released=2)
CANCELLED = dict(status="Cancelled", held=False, remaining=0, released=0, cancelled=2)

GRANT = "Released allowance 0 → 2"
SHIP = "Remaining 3 → 2 · Released allowance 2 → 1"
CANCEL = ("Status Packed → Cancelled · Held true → false · Remaining 2 → 0 · "
          "Released allowance 1 → 0 · Cancelled units 0 → 2")


def require(label, actual, expected):
    """Compare exact JSON structures, including the distinction between false and zero."""
    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise WrongObservation(label, expected, actual)


def check_history(label, reply, key, opening, edits):
    """Verify the entire visible history including field membership, ordering and redaction."""
    status, body = reply
    require(label + "/status", status, 200)
    require(label + "/envelope", sorted(body) if isinstance(body, dict) else None, ["changes", "id", "opening"])
    require(label + "/id", body["id"], key)
    require(label + "/opening", body["opening"], opening)
    entries = body["changes"]
    require(label + "/count", len(entries) if isinstance(entries, list) else None, len(edits))
    before = opening
    for entry, (after, summary) in zip(entries, edits):
        require(label + "/shape", sorted(entry) if isinstance(entry, dict) else None, ["fields", "summary"])
        fields = {name: dict(before=value, after=after[name])
                  for name, value in before.items() if value != after[name]}
        require(label + "/fields", entry["fields"], fields)
        require(label + "/summary", entry["summary"], summary)
        before = after


def observe(host, label, key, opening, edits):
    """Cross-check history against the expected shipping view, reservation balance and stock."""
    check_history(label, get(host, f"/orders/{key}/history"), key, opening, edits)
    current = edits[-1][0] if edits else opening
    shipping = dict(current, id=key)
    cancelled = shipping.pop("cancelled")
    require(label + "/shipping", http(host, key=key), (200, shipping))
    outstanding = current["remaining"]
    balance = dict(id=key, status=current["status"], shipped=3 - outstanding - cancelled,
                   outstanding=outstanding, cancelled=cancelled)
    require(label + "/balance", get(host, f"/orders/{key}/reservation-balance"), (200, balance))
    sku = "widget" if key == "legacy" else "sample-stock"
    status, stock = get(host, f"/inventory/{sku}")
    require(label + "/stock-status", status, 200)
    require(label + "/stock", stock.get("available") if isinstance(stock, dict) else None, 7 + cancelled)


def exercise(host, db, migration, fault):
    """Run the fixed HTTP schedule, force a real commit failure and recheck after two restarts."""
    checks = []
    sample = []
    legacy = []

    def inspect(label, key="sample"):
        """Record a checkpoint only after the history and independent business reads agree."""
        if key == "sample":
            observe(host, label, key, SAMPLE, sample)
        else:
            observe(host, label, key, LEGACY, legacy)
        checks.append(label)

    with serve(host):
        inspect("opening", "legacy")
        inspect("second-order")
        require("missing", get(host, "/orders/absent/history")[0], 404)
        response = command(host, "curl", "-sS", "--max-time", "5", "-X", "POST", "-w", "\n%{http_code}",
                           "http://127.0.0.1:5088/orders")
        created, status = response.stdout.rsplit("\n", 1)
        require("create", status, "201")
        new_id = json.loads(created)["id"]
        draft = dict(status="Draft", held=False, remaining=1, released=0, cancelled=0)
        check_history("created", get(host, f"/orders/{new_id}/history"), new_id, draft, [])
        require("rejection", http(host, "ship", 1, "sample")[0], 409)
        inspect("rejected")
        require("repeat-hold", http(host, "hold", key="sample")[0], 200)
        inspect("unchanged")
        require("release", http(host, "release-quantity", 2, "sample")[0], 200)
        sample.append((GRANTED, GRANT))
        inspect("grant")
        require("ship", http(host, "ship", 1, "sample")[0], 200)
        sample.append((LEGACY, SHIP))
        inspect("shipped")
        # The two orders have the same visible state now but different pasts.
        inspect("isolated", "legacy")
        require("cancel", http(host, "cancel-remainder", key="sample")[0], 200)
        sample.append((CANCELLED, CANCEL))
        inspect("cancelled")

        sql(db, fault)
        failed, _ = http(host, "cancel-remainder")
        if scalar(db, "SELECT is_called FROM audit_fault_witness") != "t":
            raise RuntimeError("The deferred commit fault was never reached")
        require("rollback-response", 500 <= failed < 600, True)
        inspect("rollback", "legacy")
        # Remove the injected function and its dependent trigger from this isolated fixture.
        sql(db, "DROP FUNCTION interrupt_cancel() CASCADE")

    with serve(host):
        inspect("restart-rollback", "legacy")
        inspect("restart-success")
        require("retry", http(host, "cancel-remainder")[0], 200)
        legacy.append((CANCELLED, CANCEL))
        inspect("retried", "legacy")

    if migration:
        sql(db, migration)
    with serve(host):
        check_history("created-restart", get(host, f"/orders/{new_id}/history"), new_id, draft, [])
        inspect("upgrade-again", "legacy")
        require("replay", http(host, "cancel-remainder")[0], 200)
        inspect("replayed", "legacy")
        inspect("preserved")
    return dict(kind="passed", checkpoints=checks, commitFaultWitnessed=True)
