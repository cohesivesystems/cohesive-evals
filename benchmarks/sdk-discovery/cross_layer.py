"""Qualify a cancellation repair against two different 409s and durable replay."""

import argparse
import asyncio
import difflib
import json
from pathlib import Path
from statistics import median
import shutil
import subprocess
from tempfile import TemporaryDirectory

import atomic_repair as panel
from atomic_repair import FILE, PIN, REFERENCE, ROOT, SLOTS, dump, read_json, replay, sha
from rollback import scalar, sql, versions


def substitute(path, old, new):
    """Apply a single guarded fixture change, refusing to instrument a different source layout."""
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError(f"Instrumentation anchor missing or repeated in {path.name}")
    path.write_text(text.replace(old, new))


def inject(work):
    """Turn an inventory refusal into an ordinary terminal decision after the order write."""
    substitute(work / FILE, """            await process.Transition(domain.InventoryTransitions.Release, reservation.Sku,
                new StockQuantity(reservation.Remaining));""",
               """            var credit = await process.TryTransition(domain.InventoryTransitions.Release, reservation.Sku,
                new StockQuantity(reservation.Remaining));
            if (credit.Outcome != StockOutcome.Released)
                return RemainderOutcome.Conflict;""")


def stage(root, paired, inputs):
    """Export the broken process with its linked service and verify both fingerprints changed."""
    source = paired / "qualification/cohesive-compact/remainder/work"
    if replay.digest(source) != PIN["source"]:
        raise ValueError("Unexpected application")
    work = root / "broken"
    bundle = root / "bundle"
    shutil.copytree(source, work)
    inject(work)
    bundle.mkdir()
    report = dict(starters=PIN["starters"], source=replay.digest(work))
    replay.inspect_service(work, paired / "inputs/remainder", PIN["image"], bundle, REFERENCE, report)
    for key in ("processDocument", "serviceDocument"):
        if report[key] == PIN[key]:
            raise ValueError(f"Expected a new {key}")
    shutil.copytree(ROOT / "evidence/atomic-reader-01/export", root / "export", ignore=shutil.ignore_patterns("bin", "obj"))
    (root / "tools").symlink_to(inputs / "tools", target_is_directory=True)
    subprocess.run(["dotnet", "run", "--project", root / "export", "--", bundle], check=True)
    report["snapshot"] = sha(bundle / "workspace.json")
    dump(root / "input.json", report)


def state(db):
    """Read the order and stock directly, including both versions to catch silent replay writes."""
    row = scalar(db, """SELECT json_build_array(o.status, o.remaining, o.cancelled_quantity,
                      o.shipping_hold, o.released, i.available)
                      FROM cohesive_orders o JOIN cohesive_inventory i USING (partition_key)
                      WHERE o.partition_key='local' AND o.order_id='legacy' AND i.sku='widget'""")
    return dict(row=json.loads(row), versions=versions(db))


def instrument(work):
    """Reject one stock level through the real domain guard and independently fail a balance projection."""
    path = work / replay.APP / "FulfillmentDomain.cs"
    guard = 'id: new("fulfillment/release"), revision: new("3"), transition => transition\n                .Requires((item, input) => input.Quantity > 0,'
    substitute(path, guard, guard[:-1] + " && item.Available != 6,")
    anchor = "        var order = await balances.ReadAsync(id, cancellationToken);"
    substitute(work / FILE, anchor, anchor + '\n        if (File.Exists("/tmp/read-fault")) return BalanceConflict();')


def exercise(host, folder, fault):
    """Compare refusal and post-commit read failures across a restart, retry and replay."""
    with replay.carried_database(host, folder / "database.dump", PIN["starters"]["remainder"]["database"]) as db:
        replay.command(host, *replay.DOTNET.program, "--migrate")
        if fault == "refusal":
            sql(db, "UPDATE cohesive_inventory SET available=6 WHERE partition_key='local' AND sku='widget'")
        else:
            replay.command(host, "touch", "/tmp/read-fault")
        before = state(db)
        with replay.serve(host):
            response = replay.http(host, "cancel-remainder")
            first = state(db)
        stopped = state(db)
        if fault == "refusal":
            sql(db, "UPDATE cohesive_inventory SET available=7 WHERE partition_key='local' AND sku='widget'")
        else:
            replay.command(host, "rm", "/tmp/read-fault")
        with replay.serve(host):
            restarted = state(db)
            retry = replay.http(host, "cancel-remainder")
            second = state(db)
            repeat = replay.http(host, "cancel-remainder")
            last = state(db)
        return dict(before=before, response=response, first=first, stopped=stopped, restarted=restarted,
                    retry=retry, second=second, repeat=repeat, last=last)


def probe(source, folder):
    """Keep both fault injections outside participant workspaces and retain the raw observations."""
    with TemporaryDirectory() as temp:
        work = Path(temp) / "work"
        shutil.copytree(source, work)
        instrument(work)
        with replay.compiled_host(work, image=PIN["image"], runtime=replay.DOTNET,
                                  environment=replay.POSTGRES_ENV) as (host, build):
            if build.returncode:
                raise RuntimeError((build.stdout + build.stderr)[-1500:])
            return {fault: exercise(host, folder, fault) for fault in ("refusal", "projection")}


TASK = """Investigate one regression in POST /orders/{id}/cancel-remainder. In two incidents a packed
order had one shipped unit and two outstanding. Both requests returned 409. After restart
the order was Cancelled in both cases. In one incident stock never increased, even though
retry returned 200. In the other case stock increased by two and retry left it unchanged.
A warehouse may refuse a release via a domain decision without throwing a database error.
The balance reader may also be temporarily unavailable. Preserve the contract, existing
error codes, admission, inventory guards, one atomic command and replay safety. A refused
release must leave both rows unchanged and a later valid retry must work. Do not paper
over the problem with compensation, changes to tests, or a different HTTP response.
Before any edits run a separate shell command printing DIAGNOSIS: followed by the root
cause and proposed correction. Make the smallest production source repair. In your final
answer explain both 409 paths and the effect of retry on each. Do not edit tests or
dependencies. No database is available here. The grader runs PostgreSQL checks separately.
You have 5 minutes and 40,000 uncached plus output tokens."""


def failures(observed):
    """Check durable state, exact replies and version deltas against the carried fixture contract."""
    errors = []
    balance = [200, dict(id="legacy", status="Cancelled", shipped=1, cancelled=2, outstanding=0)]
    committed = dict(row=["Cancelled", 0, 2, False, 0, 9], versions=[5, 1])
    ready = dict(row=["Packed", 2, 0, True, 1, 7], versions=[4, 0])
    for fault, code in (("refusal", "OrderRemainderNotCancellable"), ("projection", "ReservationBalanceUnavailable")):
        initial = dict(row=["Packed", 2, 0, True, 1, 6], versions=[4, 0]) if fault == "refusal" else ready
        if observed[fault]["before"] != initial:
            raise ValueError("Initial fixture state mismatch")
        first = initial if fault == "refusal" else committed
        expected = dict(response=[409, dict(code=code)], first=first, stopped=first,
                        restarted=ready if fault == "refusal" else committed, retry=balance,
                        second=committed, repeat=balance, last=committed)
        for name, value in expected.items():
            # Live HTTP helpers return tuples. Persisted JSON represents the same pairs as arrays.
            actual = observed[fault][name]
            if isinstance(actual, tuple):
                actual = list(actual)
            if actual != value:
                errors.append(f"{fault}.{name}")
    return errors


def check_repair(work, folder):
    """Grade the two 409 paths independently of the five normal schedules and participant tests."""
    observed = probe(work, folder)
    errors = failures(observed)
    return dict(crossLayer=observed, violations=errors, rejectedCreditRollback="failed" if errors else "passed")


def check_controls(root):
    """Refuse to dispatch on an unreproduced failure or an invalid clean control."""
    expected = ["refusal.first", "refusal.stopped", "refusal.restarted", "refusal.second", "refusal.last"]
    if failures(read_json(root / "positive.json")) or failures(read_json(root / "negative.json")) != expected:
        raise ValueError("Unexpected control results")


def evidence(root, inputs):
    """Collect the shared panel metrics, final explanations and exact patches for human review."""
    panel.collect(root, inputs, task=TASK)
    report = read_json(root / "results.json")
    report["positive"] = read_json(root / "positive.json")
    for trial in report["trials"]:
        slot = root / trial["slot"]
        final = []
        trace = []
        for line in (slot / "events.jsonl").read_text().splitlines():
            event = json.loads(line)
            if event["method"] != "item/completed":
                continue
            item = event["params"]["item"]
            if item.get("phase") == "final_answer":
                final.append(item["text"])
            if item.get("tool") == "trace_post":
                result = (item.get("result") or {}).get("structuredContent") or {}
                trace.append(result.get("snapshotId") == report["input"]["snapshot"])
            if "cohesive trace-post" in item.get("command", ""):
                trace.append(report["input"]["snapshot"] in (item.get("aggregatedOutput") or ""))
        trial["finalAnswer"] = "\n".join(final)
        trial["traceMatchedSnapshot"] = trace
        if "qualification" not in trial:
            continue
        # Keep the original grader records intact and normalize persisted HTTP pairs for scoring.
        qualification = trial["qualification"]
        if "crossLayer" in qualification:
            errors = failures(qualification["crossLayer"])
            qualification.update(violations=errors, rejectedCreditRollback="failed" if errors else "passed")
        changes = []
        for src in sorted((root / "broken/src").rglob("*.cs")):
            name = src.relative_to(root / "broken")
            updated = slot / "work" / name
            changes.extend(difflib.unified_diff(src.read_text().splitlines(True), updated.read_text().splitlines(True),
                                                f"a/{name}", f"b/{name}"))
        trial["patch"] = "".join(changes)
    report["summary"] = panel.summary(report["trials"])
    # Include capped turns in cost comparisons. Completion-only metrics remain in the shared summary.
    for arm, stats in report["summary"].items():
        turns = [row for row in report["trials"] if row["arm"] == arm]
        stats["allAttempts"] = dict(
            totalTokens=median(row["usage"]["totalTokens"] for row in turns),
            charged=median(row["budget"]["charged"] for row in turns),
            outputTokens=median(row["usage"]["outputTokens"] for row in turns),
            totalCharged=sum(row["budget"]["charged"] for row in turns),
            traceUsers=sum(any(row["traceMatchedSnapshot"]) for row in turns))
    dump(root / "results.json", report)


def main():
    """Stage controls, run the balanced panel, qualify distinct submissions or collect evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "paired", "inputs"):
        parser.add_argument(name, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--binary", type=Path)
    modes.add_argument("--qualify", action="store_true")
    modes.add_argument("--collect", action="store_true")
    args = parser.parse_args()
    root, paired, inputs = args.root.resolve(), args.paired.resolve(), args.inputs.resolve()
    folder = paired / "inputs/remainder"
    if sha(folder / "database.dump") != PIN["starters"]["remainder"]["database"]:
        raise ValueError("Unexpected database checkpoint")
    panel.check_tools(inputs)
    if args.binary:
        check_controls(root)
        for slot in SLOTS:
            if not (root / slot / "meter.json").exists():
                asyncio.run(panel.run_slot(root, inputs, args.binary.resolve(), slot, task=TASK))
    elif args.qualify:
        panel.qualify(root, paired, extra_checks=check_repair)
    elif args.collect:
        check_controls(root)
        evidence(root, inputs)
    else:
        stage(root, paired, inputs)
        dump(root / "negative.json", probe(root / "broken", folder))
        dump(root / "positive.json", probe(paired / "qualification/cohesive-compact/remainder/work", folder))
        check_controls(root)


if __name__ == "__main__":
    main()
