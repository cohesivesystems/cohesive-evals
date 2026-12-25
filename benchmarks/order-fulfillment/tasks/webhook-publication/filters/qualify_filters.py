"""Grade W8 from public commands, independently signed ledgers and operator observations."""

import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "versions"))
sys.path.insert(0, str(HERE.parent / "ordering"))
from qualify_versions import (FILE, SHIP, WrongObservation, attempts, check_event, check_wire,
                              command, create_draft, credential, enable, expect, operation, provision,
                              restored, signed_receivers, subscriptions, t, until)
from qualify_ordering import independent_order, interrupt, ship

# Enumerate the product expectations separately from both the configuration and the applications.
CASES = {
    "progress": (("partial", "all"), {"a": {"first", "cancel"}, "b": {"first", "last", "single"}}, "a", "first"),
    "completion": (("all", "final"), {"a": {"first", "last", "single", "cancel"}, "b": {"last", "single"}}, "b", "last"),
}
VERSIONS = {"a": 1, "b": 2}


def settings(filters):
    """Use mixed W7 payload contracts and narrow B's grant even though it requests both topics."""
    customers = subscriptions(1, 2)
    customers[1]["granted"] = [SHIP]
    for customer, choice in zip(customers, filters):
        customer["shipmentFilter"] = choice
    return customers


def inspect(logs, wanted, single=None, draft=None):
    """Classify facts by controlled orders and balances and reject any unselected attempt."""
    identities = {}
    accepted = {}
    for name, rows in logs.items():
        seen = {}
        confirmed = set()
        for row in rows:
            check_wire(row, name, "current")
            body = row["body"]
            expect("event/json", isinstance(body, dict), True)
            order = body.get("orderId")
            if order == "legacy":
                data = body if name == "a" else body.get("data")
                expect("event/data", isinstance(data, dict), True)
                remaining = data.get("remaining" if name == "a" else "outstandingUnits")
                expect("event/balance", type(remaining) is int and remaining in (0, 1), True)
                fact = "first" if remaining == 1 else "last"
            elif single is not None and order == single:
                fact, remaining = "single", 0
            elif draft is not None and order == draft:
                fact, remaining = "cancel", None
            else:
                raise WrongObservation("event/order", "known order", order)
            expect(f"filter/{name}/{fact}", fact in wanted[name], True)
            key = row["key"]
            expect("event/common", identities.setdefault(fact, key), key)
            deliveries = seen.setdefault(fact, [])
            deliveries.append(row)
            check_event({name: deliveries}, VERSIONS, "current", order, remaining)
            if fact == "last" and "first" in wanted[name]:
                expect("event/ordering", "first" in confirmed, True)
            if row["ack"]:
                confirmed.add(fact)
        accepted[name] = confirmed
    expect("event/distinct", len(set(identities.values())), len(identities))
    return accepted, identities


def histories(host, wanted, identities):
    """Use witness IDs to detect suppressed HTTP sends that nevertheless entered operator history."""
    result = {}
    for name, selected in wanted.items():
        for fact, key in identities.items():
            status, entries = operation(host, name, key)
            if fact not in selected:
                expect("history/excluded", status, 404)
                expect("manual/excluded", operation(host, name, key, send=True)[0], 404)
                continue
            expect("history/visible", status, 200)
            expect("history/nonempty", isinstance(entries, list) and bool(entries), True)
            expect("history/automatic", all(item["kind"] == "automatic" for item in entries), True)
            expect("history/ack", entries[-1]["outcome"], "acknowledged")
            result[name, fact] = entries
    return result


def exercise(host, runtime, keys, case):
    """Leave both receivers offline through the order change and replace only the sender."""
    _, wanted, target, selected = CASES[case]
    with t.serve(host, runtime=runtime):
        expect("grant", t.http(host, "release-quantity", 1)[0], 200)
        ship(host, "legacy", 1)
        ship(host, "legacy", 0)
        expect("offline/final", t.http(host)[1]["remaining"], 0)
        interrupt(host)

    with signed_receivers(host, keys) as receivers:
        def logs():
            """Read all attempts without access to the application's persistence."""
            return {name: attempts(container) for name, container in receivers.items()}

        for receiver in receivers.values():
            enable(receiver)
        with t.serve(host, runtime=runtime):
            legacy = {name: facts & {"first", "last"} for name, facts in wanted.items()}
            until("filter/legacy", lambda: inspect(logs(), wanted)[0] == legacy)
            others = []
            independent_order(host, others)
            single = others[0]
            draft = create_draft(host)
            expect("draft/distinct", draft in (single, "legacy"), False)
            expect("cancel", t.http(host, "cancel", key=draft)[0], 200)
            until("filter/complete", lambda: inspect(logs(), wanted, single, draft)[0] == wanted)
            time.sleep(.6)
            before = logs()
            _, ids = inspect(before, wanted, single, draft)
            old = histories(host, wanted, ids)
            expect("manual/status", operation(host, target, ids[selected], send=True)[0], 204)
            time.sleep(.5)
            after = logs()
            for name, rows in before.items():
                expect("manual/prefix", after[name][:len(rows)], rows)
                expect("manual/only", len(after[name]), len(rows) + int(name == target))
            original = next(row for row in before[target] if row["key"] == ids[selected])
            check_wire(after[target][-1], target, "current", original=original)
            inspect(after, wanted, single, draft)
            for (name, fact), previous in old.items():
                status, entries = operation(host, name, ids[fact])
                expect("manual/history", status, 200)
                if (name, fact) == (target, selected):
                    expect("manual/append", entries[:-1], previous)
                    expect("manual/kind", entries[-1]["kind"], "manual")
                    expect("manual/ack", entries[-1]["outcome"], "acknowledged")
                else:
                    expect("manual/untouched", entries, previous)

        invalid = "WEBHOOK_SUBSCRIPTIONS=" + json.dumps(settings(("all", "unsupported")))
        failed = command(host, "timeout", "8", "env", invalid, *runtime.program, *runtime.listen,
                         check=False, timeout=12)
        expect("startup/filter", failed.returncode not in (0, 124, 125, 126, 127), True)
        with t.serve(host, runtime=runtime):
            time.sleep(1.2)
            expect("restart/quiet", logs(), after)
            expect("restart/balance", t.http(host)[1]["remaining"], 0)

    accepted, _ = inspect(after, wanted, single, draft)
    return {name: dict(received=sorted(accepted[name]), commits=sum(row["fresh"] for row in rows),
                       attempts=len(rows), redelivered=selected if name == target else None)
            for name, rows in after.items()}


def qualify(arm, parent, work, case):
    """Grade one selection matrix on the inherited checkpoint, separating build and setup errors."""
    keys = {name: credential("current") for name in VERSIONS}
    with restored(arm, parent, work, settings(CASES[case][0]), configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE, WEBHOOK_OPERATOR=secrets.token_hex(24)) as (host, runtime, database, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        result = exercise(host, runtime, keys, case)
    return dict(kind="passed", database=database, customers=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    outcomes = {}
    for case in CASES:
        try:
            outcomes[case] = qualify(args.arm, args.parent.resolve(), args.work.resolve(), case)
        except WrongObservation as error:
            outcomes[case] = error.result
        except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            outcomes[case] = dict(kind="setup", detail=str(error)[-1000:])
        print(case, outcomes[case], flush=True)
    t.record(args.output, dict(source=t.digest(args.work.resolve()), schedules=outcomes))
    raise SystemExit(any(result["kind"] != "passed" for result in outcomes.values()))
