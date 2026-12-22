"""Grade W2 using public order responses and two independently retained receiver ledgers."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from verify import (DLL, URL, WrongObservation, attempts, command, expect, external_service, interrupt,
                    sql, t, until)

SHIP = "shipment"
CANCEL = "draft-cancelled"
BOTH = [SHIP, CANCEL]
# Expectations are enumerated by hand, independent of application selection logic.
CASES = {
    "shared-shipment": ([(BOTH, BOTH), ([SHIP], BOTH)], {SHIP: {"a", "b"}, CANCEL: {"a"}}),
    "split-choice": ([(BOTH, [SHIP]), (BOTH, [CANCEL])], {SHIP: {"a"}, CANCEL: {"b"}}),
    "shared-cancellation": ([([CANCEL], BOTH), (BOTH, BOTH)], {SHIP: {"b"}, CANCEL: {"a", "b"}}),
    "empty": ([], {SHIP: set(), CANCEL: set()}),
}
URLS = {"a": URL, "b": "http://127.0.0.1:8185/partner"}


def inspect(logs, draft, expected):
    """Reject any unauthorized attempt, unstable identity, duplicate effect or private field."""
    observed = set()
    acknowledged = set()
    identities = {}
    for recipient, rows in logs.items():
        seen = set()
        for row in rows:
            if "invalid" in row:
                raise WrongObservation("authentication/" + recipient, "valid", row["invalid"])
            expect("routing/path", row["path"], "/shipments" if recipient == "a" else "/partner")
            body = row["body"]
            expect("routing/json", isinstance(body, dict), True)
            key = row["key"]
            expect("routing/key", isinstance(key, str) and bool(key.strip()), True)
            if body.get("orderId") == draft:
                topic = CANCEL
                public = dict(eventId=key, orderId=draft, status="Cancelled")
            else:
                topic = SHIP
                public = dict(eventId=key, orderId="legacy", quantity=1, remaining=1)
                expect("routing/quantities", all(type(body.get(k)) is int for k in ("quantity", "remaining")), True)
            expect("routing/payload", body, public)
            expect("routing/authorized", recipient in expected[topic], True)
            expect("routing/identity", identities.setdefault(topic, key), key)
            expect("routing/customer-commit", row["fresh"], key not in seen)
            seen.add(key)
            observed.add((topic, recipient))
            if row["ack"]:
                acknowledged.add((topic, recipient))
    expect("routing/distinct", len(set(identities.values())), len(identities))
    return observed, acknowledged


def create_draft(host):
    """Create one order through the public route and return its assigned identifier."""
    body, status = command(host, "curl", "-sS", "--max-time", "5", "-X", "POST", "-w", "\\n%{http_code}",
                           "http://127.0.0.1:5088/orders").stdout.rsplit("\n", 1)
    expect("draft/create", int(status), 201)
    return json.loads(body)["id"]


def exercise(host, runtime, receivers, expected, *, on_restart=None):
    """Keep the same receivers through two restarts and compare all attempts with the allowed pairs."""
    wanted = {(topic, recipient) for topic, customers in expected.items() for recipient in customers}

    def logs():
        """Return all independent ledger entries including retries."""
        return {name: attempts(container) for name, container in receivers.items()}

    with t.serve(host, runtime=runtime):
        draft = create_draft(host)
        expect("draft/missing", t.http(host, "cancel", key="missing")[0], 404)
        expect("draft/reject", t.http(host, "cancel")[0], 409)
        expect("ship/reject", t.http(host, "ship", 2)[0], 409)
        status, result = t.http(host, "ship", 1)
        expect("ship/status", status, 200)
        expect("ship/remaining", result["remaining"], 1)
        cancelled = (200, dict(id=draft, status="Cancelled"))
        for _ in range(2):
            expect("draft/cancel", t.http(host, "cancel", key=draft), cancelled)
        until("routing/before-crash", lambda: inspect(logs(), draft, expected)[0] == wanted)
        time.sleep(.4)
        interrupt(host)
    seen, ready = inspect(logs(), draft, expected)
    expect("routing/before-restart", sorted(seen), sorted(wanted))
    expect("routing/withheld", sorted(ready), [])
    if on_restart is not None:
        on_restart()
    for receiver in receivers.values():
        subprocess.run(["docker", "exec", receiver, "touch", "/tmp/ack"], check=True)
    with t.serve(host, runtime=runtime):
        expect("draft/replay", t.http(host, "cancel", key=draft), cancelled)
        until("routing/recovered", lambda: inspect(logs(), draft, expected)[1] == wanted)
        # A returned reservation balance is a different operation from cancelling a draft.
        expect("grant/release", t.http(host, "release-quantity", 1)[0], 200)
        expect("reservation/return", t.http(host, "cancel-remainder")[0], 200)
        time.sleep(.8)
        delivered = logs()
        observed, ready = inspect(delivered, draft, expected)
        expect("routing/exact", sorted(observed), sorted(wanted))
        expect("routing/acknowledged", sorted(ready), sorted(wanted))
    with t.serve(host, runtime=runtime):
        time.sleep(1.2)
        expect("routing/quiet", logs(), delivered)
    return {name: dict(events=sorted(topic for topic, who in wanted if who == name),
                       attempts=len(rows), commits=sum(row["fresh"] for row in rows))
            for name, rows in delivered.items()}


@contextmanager
def restored(arm, parent, work, subscribers, *, configure=None, **extra):
    """Build a host for the given customers and restore its isolated pre-shipment checkpoint."""
    native = arm == "alchemy"
    runtime = t.NODE if native else t.DOTNET
    seed = parent if native else HERE.parents[1] / "remainder/evidence" / arm
    checkpoint = t.read_json(seed / "checkpoint.json")
    database = checkpoint["databaseSha256"]
    options = dict(image=checkpoint["image"]) if native else {}
    env = dict(t.POSTGRES_ENV if native else {}, **extra, SHIPMENT_WEBHOOK=URL,
               WEBHOOK_SUBSCRIPTIONS=json.dumps(subscribers))
    with t.compiled_host(work, runtime=runtime, environment=env, **options) as (host, build):
        if build.returncode:
            yield host, runtime, database, build
            return
        if configure is not None:
            configure(host)
        with t.carried_database(host, seed / "database.dump", database) as db:
            if native:
                command(host, *runtime.program, "--migrate")
            elif arm == "conventional":
                command(host, "dotnet", DLL, "--migrate-only=true")
            else:
                sql(db, (HERE.parents[1] / "remainder/repairs/cohesive.sql").read_text())
            yield host, runtime, database, build


def qualify(arm, parent, work, cases):
    """Restore a fresh W1 archive per fixed configuration and report build failures separately."""
    result = {}
    for name in cases:
        settings, expected = CASES[name]
        subscribers = [dict(id=key, url=URLS[key], granted=grant, requested=choice)
                       for key, (grant, choice) in zip(URLS, settings)]
        with restored(arm, parent, work, subscribers) as (host, runtime, database, build):
            if build.returncode:
                return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
            receiver = HERE.parent / "receiver.py"
            with external_service(host, receiver, 8184) as first, external_service(
                    host, HERE / "second.py", 8185, modules=[receiver]) as second:
                result[name] = exercise(host, runtime, {"a": first, "b": second}, expected)
    return dict(kind="passed", source=t.digest(work), database=database, schedules=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", choices=CASES)
    args = parser.parse_args()
    try:
        report = qualify(args.arm, args.parent.resolve(), args.work.resolve(), [args.case] if args.case else CASES)
    except WrongObservation as error:
        report = error.result
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        report = dict(kind="setup", detail=str(error), stderr=str(getattr(error, "stderr", ""))[-900:])
    t.record(args.output, report)
    print(report)
    raise SystemExit(report["kind"] != "passed")
