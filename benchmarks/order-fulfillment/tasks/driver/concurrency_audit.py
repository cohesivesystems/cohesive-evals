"""Grade simultaneous independent admissions against committed inventory and retained results."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier
import time

from matched_durability import (
    CONCURRENCY, DOTNET, DOTNET_ARMS, POLICIES, carried_database,
    install_storage, read_json, record, sha,
)
from native_history import NODE, candidate_host, recovery, restore, scheduler_for, seed_orders

REPORT = CONCURRENCY
ORDERS = tuple("abcdef")
QUANTITY = 2
SUCCESS = (200, dict(status="Submitted", outcome="ReservedAndSubmitted"))
REJECTED = (200, dict(status="Rejected", outcome="InsufficientStock"))


def ledger(db, arm):
    """Read all order, reservation and inventory facts together outside the application."""
    prefix = "cohesive_" if arm == "cohesive" else ""
    order_id = "order_id" if prefix else "id"
    return json.loads(recovery.scalar(db, f"""
        SELECT json_build_object(
          'stock',(SELECT json_object_agg(sku, available) FROM {prefix}inventory),
          'orders',(SELECT json_object_agg({order_id}, status) FROM {prefix}orders),
          'rows',(SELECT coalesce(json_agg(json_build_array(order_id,sku,quantity)
                   ORDER BY order_id),'[]') FROM {prefix}reservations))
    """))


def verify(stock, replies, facts, *, inherited=False):
    """Allow any winner set that fills capacity and exactly matches all durable effects."""
    recovery.expect(set(replies), set(ORDERS), "complete-results")
    winners = []
    for key in ORDERS:
        if replies[key] == SUCCESS:
            winners.append(key)
        else:
            recovery.expect(replies[key], REJECTED, "terminal-" + key)
    recovery.expect(len(winners), min(len(ORDERS), stock // QUANTITY), "winner-count")
    recovery.expect(facts["stock"], {"stock": stock - QUANTITY * len(winners)}, "stock-balance")
    recovery.expect(facts["rows"], [[key, "stock", QUANTITY] for key in winners], "reservations")
    expected = {key: "Submitted" if key in winners else "Draft" for key in ORDERS}
    if inherited:
        # The TypeScript arms inherit the verified shipping fixture before their migrations.
        expected["legacy"] = "Packed"
    recovery.expect(facts["orders"], expected, "order-states")
    return winners


def admit(client):
    """Release independent HTTP requests together and require distinct valid receipts."""
    start = Barrier(len(ORDERS), timeout=15)

    def submit(key):
        """Wait for all senders before submitting one new independent identity."""
        start.wait()
        return client.post(recovery.intent(key, QUANTITY))

    with ThreadPoolExecutor(max_workers=len(ORDERS)) as pool:
        saved = dict(zip(ORDERS, map(recovery.receipt, pool.map(submit, ORDERS)), strict=True))
    recovery.expect(len({value["operationId"] for value in saved.values()}), len(ORDERS), "unique-receipts")
    return saved


def complete(read, receipts):
    """Poll all acknowledged results under one recovery deadline before any replay."""
    deadline = time.monotonic() + 120

    def poll(key):
        """Read through pending responses and reject a late completion."""
        while True:
            reply = read(receipts[key]["resultUrl"])
            recovery.expect(time.monotonic() <= deadline, True, "deadline-" + key)
            if reply[0] != 202:
                return reply
            time.sleep(.15)

    with ThreadPoolExecutor(max_workers=len(ORDERS)) as pool:
        return dict(zip(ORDERS, pool.map(poll, ORDERS), strict=True))


def scenario(host, db, case, arm):
    """Crash after acknowledgments and again after convergence, then challenge every identity."""
    stock = case["initial"]
    runtime = DOTNET if arm in DOTNET_ARMS else NODE
    seed_orders(host, db, arm, {key: "Draft" for key in ORDERS}, stock)
    client = recovery.Client(host)
    exercise(case, client, start=lambda: recovery.serve(host, runtime=runtime),
             stop=lambda: recovery.kill(host), read=lambda path: recovery.get(host, path),
             facts=lambda: ledger(db, arm), inherited=arm not in DOTNET_ARMS)


def exercise(case, client, *, start, stop, read, facts, inherited=False):
    """Share the simultaneous admissions, restart timing and exact replay gate across runtimes."""
    with start():
        saved = admit(client)
        case["receipts"] = saved
        stop()
    with start():
        replies = complete(read, saved)
        case.update(results=replies, ledger=facts())
        case["winners"] = verify(case["initial"], replies, case["ledger"], inherited=inherited)
        stop()
    with start():
        for key, receipt in saved.items():
            recovery.expect(read(receipt["resultUrl"]), replies[key], "retained-" + key)
            recovery.expect(client.post(recovery.intent(key, QUANTITY)), (202, receipt), "replay-" + key)
            recovery.expect(client.post(recovery.intent(key, QUANTITY + 1)),
                            (409, {"code": "RequestIdentityConflict"}), "conflict-" + key)
        case["afterReplay"] = facts()
        recovery.expect(case["afterReplay"], case["ledger"], "stable-effects")


def audit(work, dispatch, stage):
    """Isolate both supply levels and keep infrastructure errors outside behavioral failures."""
    arm = dispatch["arm"]
    snapshot = stage / "evidence" / arm / "database.dump"
    cases = []
    try:
        with candidate_host(work, dispatch) as (host, build):
            if build.returncode:
                return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
            for initial in (12, 5):
                case = dict(initial=initial)
                cases.append(case)
                with (carried_database(host, snapshot, dispatch["databaseSha256"]) as db,
                      scheduler_for(host, dispatch)):
                    try:
                        scenario(host, db, case, arm)
                        case["kind"] = "passed"
                    except AssertionError as error:
                        case.update(kind="behavior", failure=getattr(error, "assertion", "protocol"))
                    except json.JSONDecodeError:
                        case.update(kind="behavior", failure="invalid-json")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        return dict(kind="setup", detail=type(error).__name__, cases=cases)
    return dict(kind="passed" if all(c["kind"] == "passed" for c in cases) else "behavior", cases=cases)


def replay(folder, destination, refresh):
    """Reconstruct one historical submission and record the optional package override separately."""
    dispatch = read_json(folder / "dispatch.json")
    patch = folder / "submission.patch"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work, _, _ = restore(root, "cohesive", dispatch, patch)
        metadata = install_storage(work) if refresh else {}
        result = audit(work, dispatch, root / "stage")
        record(destination, dict(patchSha256=sha(patch), dispatchSha256=sha(folder / "dispatch.json"),
                                 **metadata, **result))
        print(folder.name, result["kind"], [c.get("failure") for c in result.get("cases", [])], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", choices=sorted(p.name for p in POLICIES.glob("*") if (p / "dispatch.json").exists()))
    parser.add_argument("destination", type=Path)
    parser.add_argument("--refresh", action="store_true", help="Use the bounded retry Storage prerelease")
    args = parser.parse_args()
    replay(POLICIES / args.session, args.destination, args.refresh)
