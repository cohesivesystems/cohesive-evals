"""Compare W6 operator history with signed, independently retained receiver attempts."""

import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "isolation"))
from qualify_isolation import FILE, credential, enable, provision, signed_receivers
from qualify_subscriptions import (CASES, SHIP, CANCEL, URLS, WrongObservation, attempts, command,
                                   create_draft, expect, inspect, interrupt, restored, t, until)


def operation(host, customer, event, *, send=False, auth="valid"):
    """Call one operator route with an encoded event ID and keep the credential out of logs."""
    suffix = "/redeliver" if send else ""
    url = f"http://127.0.0.1:5088/operations/webhooks/{customer}{suffix}?" + urlencode(dict(eventId=event))
    header = {"valid": '-H "Authorization: Bearer $WEBHOOK_OPERATOR"',
              "invalid": '-H "Authorization: Bearer incorrect"', "absent": ""}[auth]
    script = 'curl -sS --max-time 5 -w "\\n%{http_code}" ' + header + ' -X "$1" "$2"'
    response = command(host, "sh", "-ec", script, "operator", "POST" if send else "GET", url)
    body, code = response.stdout.rsplit("\n", 1)
    if code == "200" and not send:
        try:
            return int(code), json.loads(body)
        except ValueError as error:
            raise WrongObservation("history/json", "array", "invalid JSON") from error
    return int(code), body


def verify_history(entries, rows, automatic, previous):
    """Require an append-only public history matching independent HTTP observations one for one."""
    expect("history/array", isinstance(entries, list), True)
    expect("history/count", len(entries), len(rows))
    expect("history/stable", entries[:len(previous)], previous)
    ids = set()
    for index, (entry, row) in enumerate(zip(entries, rows)):
        expect("history/shape", isinstance(entry, dict) and set(entry) == {"id", "kind", "outcome"}, True)
        identity = entry["id"]
        expect("history/id", isinstance(identity, str) and bool(identity.strip()) and identity not in ids, True)
        ids.add(identity)
        expect("history/kind", entry["kind"], "automatic" if index < automatic else "manual")
        expect("history/outcome", entry["outcome"], "acknowledged" if row["ack"] else "failed")
    return ids


def exercise(host, runtime, receivers, keys, expected):
    """Observe automatic recovery, selective manual failure and success across two replacements."""
    def logs():
        """Snapshot the ledgers without reading the sender's store."""
        return {name: attempts(container) for name, container in receivers.items()}

    enable(receivers["a"])
    with t.serve(host, runtime=runtime):
        expect("access/anonymous", operation(host, "a", "unknown", auth="absent")[0], 401)
        draft = create_draft(host)
        expect("ship", t.http(host, "ship", 1)[0], 200)
        expect("cancel", t.http(host, "cancel", key=draft)[0], 200)
        until("automatic/retry", lambda: len(attempts(receivers["b"])) >= 2)
        enable(receivers["b"])
        wanted = {(SHIP, "a"), (SHIP, "b"), (CANCEL, "a")}
        until("automatic/drained", lambda: inspect(logs(), draft, expected)[1] == wanted)
        time.sleep(1)
        original = logs()
        inspect(original, draft, expected)
        ship = original["b"][0]["key"]
        cancel = next(row["key"] for row in original["a"] if row["body"]["orderId"] == draft)
        pairs = [("a", ship), ("b", ship), ("a", cancel)]
        histories = {}
        manual = []

        def audit():
            """Require precisely the requested suffix, unmodified wire bytes and accurate histories."""
            current = logs()
            inspect(current, draft, expected)
            for name, rows in current.items():
                cut = len(original[name])
                expect("target/prefix", rows[:cut], original[name])
                suffix = [(r["key"], r["ack"]) for r in rows[cut:]]
                expect("target/only", suffix, [(key, ack) for who, key, ack in manual if who == name])
            all_ids = set()
            for customer, key in pairs:
                rows = [row for row in current[customer] if row["key"] == key]
                for row in rows:
                    expect("target/bytes", row["digest"], rows[0]["digest"])
                count = sum(row["key"] == key for row in original[customer])
                status, entries = operation(host, customer, key)
                expect("history/status", status, 200)
                pair = (customer, key)
                ids = verify_history(entries, rows, count, histories.get(pair, []))
                expect("history/distinct", ids.isdisjoint(all_ids), True)
                all_ids.update(ids)
                histories[pair] = entries

        audit()
        interrupt(host)

    keys["b"] = credential("rotated")
    provision(receivers["b"], "/tmp/active.json", keys["b"])
    provision(host, FILE, keys)
    with t.serve(host, runtime=runtime):
        audit()
        for send in (False, True):
            for auth in ("absent", "invalid"):
                expect("access/operator", operation(host, "a", ship, send=send, auth=auth)[0], 401)
            for name, event in [("a", "unknown"), ("unknown", ship), ("b", cancel)]:
                expect("access/pair", operation(host, name, event, send=send)[0], 404)
        audit()
        subprocess.run(["docker", "exec", receivers["b"], "mv", "/tmp/ack", "/tmp/pre-manual"], check=True, timeout=10)
        for name, event, ok in [("b", ship, False), ("b", ship, True), ("a", cancel, True)]:
            status, _ = operation(host, name, event, send=True)
            expect("target/status", status, 204 if ok else 502)
            manual.append((name, event, ok))
            if not ok:
                enable(receivers["b"])
            time.sleep(.5)
            audit()
        expect("order/unchanged", t.http(host)[1]["remaining"], 1)
    with t.serve(host, runtime=runtime):
        time.sleep(1.2)
        audit()
    return {name + "/" + topic: [e["kind"] + "/" + e["outcome"] for e in histories[name, key]]
            for name, topic, key in [("a", SHIP, ship), ("b", SHIP, ship), ("a", CANCEL, cancel)]}


def qualify(arm, parent, work):
    """Grade one clean source tree on the same W2 checkpoint and subscription matrix."""
    settings, expected = CASES["shared-shipment"]
    subscribers = [dict(id=name, url=URLS[name], granted=grant, requested=choice)
                   for name, (grant, choice) in zip(URLS, settings)]
    keys = {name: credential("current") for name in URLS}
    with restored(arm, parent, work, subscribers, configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE, WEBHOOK_OPERATOR=secrets.token_hex(24)) as (host, runtime, database, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, keys) as receivers:
            result = exercise(host, runtime, receivers, keys, expected)
    return dict(kind="passed", database=database, histories=result)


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
