"""Grade W7 from signed customer ledgers, public orders and W6 attempt histories."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "redelivery"))
from qualify_redelivery import (CANCEL, FILE, SHIP, URLS, WrongObservation, attempts, command,
                                create_draft, credential, enable, expect, operation, provision,
                                restored, signed_receivers, t, until, verify_history)
from qualify_subscriptions import BOTH


def subscriptions(a, b):
    """Pin both topics for two customers, varying only the public payload version."""
    return [dict(id=name, url=URLS[name], granted=BOTH, requested=BOTH, payloadVersion=version)
            for name, version in (("a", a), ("b", b))]


def configured(runtime, a, b):
    """Override the subscription environment of one process without replacing its database."""
    setting = "WEBHOOK_SUBSCRIPTIONS=" + json.dumps(subscriptions(a, b))
    return replace(runtime, program=("env", setting, *runtime.program))


def expected(key, version, order, remaining):
    """Derive the expected public JSON solely from controlled commands and receiver identity."""
    if remaining is None:
        if version == 1:
            return dict(eventId=key, orderId=order, status="Cancelled")
        return dict(eventId=key, version=2, type="draft-cancelled", orderId=order, data=dict(status="Cancelled"))
    if version == 1:
        return dict(eventId=key, orderId=order, quantity=1, remaining=remaining)
    return dict(eventId=key, version=2, type="shipment", orderId=order,
                data=dict(shippedUnits=1, outstandingUnits=remaining))


def check_wire(row, customer, label, *, original=None):
    """Check identity and authentication before any payload or original-byte comparison."""
    expect("signature/valid", row.get("invalid"), None)
    expect("signature/current", row["label"], label)
    expect("target/path", row["path"], "/shipments" if customer == "a" else "/partner")
    expect("identity/key", isinstance(row["key"], str) and bool(row["key"].strip()), True)
    if original is not None:
        expect("replay/identity", row["key"], original["key"])
        expect("replay/bytes", row["digest"], original["digest"])
        expect("replay/duplicate", row["fresh"], False)
        expect("replay/ack", row["ack"], True)


def check_event(deliveries, versions, label, order, remaining):
    """Validate one fanout, permitting transport retries with identical bytes and one effect."""
    key = None
    for customer, rows in deliveries.items():
        for index, row in enumerate(rows):
            check_wire(row, customer, label)
            if key is None:
                key = row["key"]
            expect("identity/shared", row["key"], key)
            version = versions[customer]
            body = expected(key, version, order, remaining)
            # Python equality alone conflates true, 1 and 1.0.
            expect(f"schema/v{version}", json.dumps(row["body"], sort_keys=True), json.dumps(body, sort_keys=True))
            expect("automatic/bytes", row["digest"], rows[0]["digest"])
            expect("automatic/commit", row["fresh"], index == 0)
    return key


def exercise(host, runtime, receivers, keys):
    """Compare both directions of a settled version change using the same ledgers and application."""
    ledgers = {name: [] for name in URLS}
    events = {}
    history = {}
    originals = {}
    ids = set()

    def logs():
        """Read signed observations in inbox append order."""
        return {name: attempts(receiver) for name, receiver in receivers.items()}

    def audit():
        """Require all earlier histories to survive and grow only with observed attempts."""
        all_ids = set()
        for pair, original in originals.items():
            name, key = pair
            rows = [row for row in ledgers[name] if row["key"] == key]
            status, entries = operation(host, name, key)
            expect("history/status", status, 200)
            seen = verify_history(entries, rows, len(original), history.get(pair, []))
            expect("history/unique", all_ids.isdisjoint(seen), True)
            all_ids.update(seen)
            history[pair] = entries

    def observe(versions, label, order, remaining):
        """Wait for both acknowledgements and retain the original per-recipient wire observations."""
        def fanout():
            """Recognize the next event without assuming cross-customer attempt order."""
            current = logs()
            added = {}
            for name, rows in current.items():
                offset = len(ledgers[name])
                expect("automatic/prefix", rows[:offset], ledgers[name])
                added[name] = rows[offset:]
            key = check_event(added, versions, label, order, remaining)
            if all(any(row["ack"] for row in rows) for rows in added.values()):
                return key, current, added

        key, current, added = until("automatic/fanout", fanout)
        expect("identity/distinct", key in ids, False)
        ids.add(key)
        ledgers.update(current)
        topic = CANCEL if remaining is None else SHIP
        events[label, topic] = key
        for name, rows in added.items():
            originals[name, key] = rows

    for receiver in receivers.values():
        enable(receiver)
    for label, versions, left in [("initial", dict(a=1, b=2), 1), ("rotated", dict(a=2, b=1), 0)]:
        if label == "rotated":
            for name, receiver in receivers.items():
                keys[name] = credential(label)
                provision(receiver, "/tmp/active.json", keys[name])
            provision(host, FILE, keys)
        with t.serve(host, runtime=configured(runtime, **versions)):
            if label == "initial":
                expect("grant", t.http(host, "release-quantity", 1)[0], 200)
            else:
                audit()
            status, body = t.http(host, "ship", 1)
            expect("ship/status", status, 200)
            expect("ship/remaining", body["remaining"], left)
            observe(versions, label, "legacy", left)
            draft = create_draft(host)
            expect("cancel", t.http(host, "cancel", key=draft), (200, dict(id=draft, status="Cancelled")))
            observe(versions, label, draft, None)
            time.sleep(.5)
            expect("automatic/quiet", logs(), ledgers)
            audit()
            if label == "initial":
                continue
            for topic in (SHIP, CANCEL):
                key = events["initial", topic]
                for name in URLS:
                    expect("replay/status", operation(host, name, key, send=True)[0], 204)
                    current = logs()
                    for other, rows in current.items():
                        count = len(ledgers[other])
                        expect("replay/prefix", rows[:count], ledgers[other])
                        expect("replay/target", len(rows), count + int(name == other))
                    check_wire(current[name][-1], name, label, original=originals[name, key][0])
                    ledgers.update(current)
                    audit()

    invalid = configured(runtime, 2, 3)
    failed = command(host, "timeout", "8", *invalid.program, *invalid.listen, check=False, timeout=12)
    expect("startup/version", failed.returncode not in (0, 124, 125, 126, 127), True)
    with t.serve(host, runtime=configured(runtime, 2, 1)):
        time.sleep(1.2)
        expect("restart/quiet", logs(), ledgers)
        expect("restart/balance", t.http(host)[1]["remaining"], 0)
        audit()
    result = {name: [] for name in URLS}
    for name, deliveries in result.items():
        for (phase, topic), key in events.items():
            first = originals[name, key]
            rows = [row for row in ledgers[name] if row["key"] == key]
            deliveries.append(dict(
                phase=phase, topic=topic, version=first[0]["body"].get("version", 1),
                automatic=len(first), manual=len(history[name, key]) - len(first),
                commits=sum(row["fresh"] for row in rows),
                originalBytes=all(row["digest"] == first[0]["digest"] for row in rows),
                signatures=[row["label"] for row in rows]))
    return result


def qualify(arm, parent, work):
    """Restore one W6 lineage and distinguish a build failure from a wrong observation."""
    keys = {name: credential("initial") for name in URLS}
    with restored(arm, parent, work, subscriptions(1, 2), configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE, WEBHOOK_OPERATOR=secrets.token_hex(24)) as (host, runtime, database, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, keys) as receivers:
            result = exercise(host, runtime, receivers, keys)
    return dict(kind="passed", database=database, customers=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        report = qualify(args.arm, args.parent.resolve(), args.work.resolve())
    except WrongObservation as error:
        report = error.result
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        report = dict(kind="setup", detail=str(error)[-1000:])
    report["source"] = t.digest(args.work.resolve())
    t.record(args.output, report)
    print(report)
    raise SystemExit(report["kind"] != "passed")
