"""Grade W1 using isolated restored databases, a customer ledger and the v1 remainder oracle."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from native_parent import HERE, transfer as t
from grade import SCHEDULES, WrongObservation, scenario
from grade_release import DLL, command
from reservation_partner import external_service
from rollback import scalar, sql

URL = "http://127.0.0.1:8184/shipments"


def expect(name, actual, expected):
    """Raise a named behavioral failure with the two observations."""
    if actual != expected:
        raise WrongObservation(name, expected, actual)


def until(name, observe, seconds=10):
    """Wait for observable progress, failing the named deadline on expiry."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = observe()
        if result:
            return result
        time.sleep(.1)
    raise WrongObservation(name, True, False)


def attempts(customer):
    """Read the receiver's complete log in its own container."""
    raw = subprocess.check_output(["docker", "exec", customer, "sh", "-ec",
                                   "if test -f /tmp/log; then cat /tmp/log; fi"], text=True)
    return [json.loads(line) for line in raw.splitlines()]


def inspect(rows):
    """Require a bijection between opaque delivery IDs and immutable post-shipment facts."""
    keys = {}
    for row in rows:
        body = row["body"]
        key = row["key"]
        expect("customer/path", row["path"], "/shipments")
        expect("customer/key", isinstance(key, str) and bool(key.strip()), True)
        expect("customer/json", isinstance(body, dict), True)
        left = body.get("remaining")
        expect("customer/amount", type(left) is int and left in (0, 1)
               and type(body.get("quantity")) is int, True)
        expect("customer/body", body, dict(eventId=key, orderId="legacy", quantity=1, remaining=left))
        expect("customer/immutable", keys.setdefault(left, key), key)
    expect("customer/distinct", len(set(keys.values())), len(keys))
    return {row["body"]["remaining"] for row in rows if row["ack"]}


def abort(db, arm):
    """Reject the authoritative shipment at commit and return the unchanged-state probe."""
    if arm == "alchemy":
        target = "INSERT ON alchemy_domain_objects"
        condition = "NEW.key LIKE 'event:%' AND NEW.value::jsonb#>>'{event,_tag}' = 'Shipped'"
        query = """SELECT 3-count(*) FROM alchemy_domain_objects WHERE key LIKE 'event:%'
                   AND object LIKE '%ShipmentAggregate/legacy' AND value::jsonb#>>'{event,_tag}' = 'Shipped'"""
    else:
        table, key = ("orders", "id") if arm == "conventional" else ("cohesive_orders", "order_id")
        target = "UPDATE ON " + table
        condition = "NEW.remaining < OLD.remaining"
        query = f"SELECT remaining FROM {table} WHERE {key}='legacy'"
    expect("rollback/entry", scalar(db, query), "2")
    sql(db, f"""
        CREATE SEQUENCE w1_abort;
        CREATE FUNCTION abort_shipment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM nextval('w1_abort');
            PERFORM pg_sleep(0.4);
            RAISE EXCEPTION 'injected shipment abort';
        END $$;
        CREATE CONSTRAINT TRIGGER abort_shipment AFTER {target}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ({condition})
            EXECUTE FUNCTION abort_shipment();
    """)
    return query


def interrupt(host):
    """Replace only the candidate process while retaining PostgreSQL and the customer."""
    command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def rollback(host, db, customer, arm, runtime):
    """Require an attempted write and silence even if the engine retries aborted transactions."""
    with t.serve(host, runtime=runtime), ThreadPoolExecutor(max_workers=1) as pool:
        probe = abort(db, arm)
        ship = pool.submit(t.http, host, "ship", 1)
        until("rollback/trigger", lambda: scalar(db, "SELECT is_called FROM w1_abort") == "t", 4)
        time.sleep(1.2)
        interrupt(host)
        try:
            status, _ = ship.result()
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            pass  # Aborted calls can return an empty error or be disconnected by replacement.
        else:
            expect("rollback/no-success", 200 <= status < 300, False)
        expect("rollback/unchanged", scalar(db, probe), "2")
        expect("rollback/silent", attempts(customer), [])


def exercise(host, customer, runtime, first_dll=DLL):
    """Keep the first receipt outstanding through a second shipment and hard restart."""
    with t.serve(host, runtime=runtime, dll=first_dll):
        expect("opening/remaining", t.http(host)[1]["remaining"], 2)
        expect("held/reject", t.http(host, "ship", 2)[0], 409)
        expect("grant", t.http(host, "release-quantity", 1)[0], 200)
        time.sleep(.5)
        expect("opening/silent", attempts(customer), [])
        for left in (1, 0):
            status, body = t.http(host, "ship", 1)
            expect("ship/status", status, 200)
            expect("ship/remaining", body["remaining"], left)
            if left == 1:
                first = until("customer/before-crash", lambda: attempts(customer))
                inspect(first)
                expect("customer/first", first[0]["body"]["remaining"], 1)
        expect("terminal/reject", t.http(host, "ship", 1)[0], 409)
        interrupt(host)
    before = attempts(customer)
    expect("customer/withheld", sorted(inspect(before)), [])
    subprocess.run(["docker", "exec", customer, "touch", "/tmp/ack"], check=True)
    with t.serve(host, runtime=runtime):
        expect("recovery/remaining", t.http(host)[1]["remaining"], 0)
        until("customer/recovered", lambda: inspect(attempts(customer)) == {1, 0})
        time.sleep(1)
        rows = attempts(customer)
        inspect(rows)
        expect("customer/commits", sum(row["fresh"] for row in rows), 2)
    with t.serve(host, runtime=runtime):
        time.sleep(1.2)
        expect("customer/quiet-restart", attempts(customer), rows)
    return dict(attempts=len(rows), beforeCrash=len(before), customerCommits=sum(r["fresh"] for r in rows),
                acknowledgedRemaining=sorted(inspect(rows)), quietRestart=True)


def inherited(host, customer, runtime, seed, variant):
    """Supplement v1 checks with the customer effects of the observed serial or racing outcome."""
    successful = []

    def tracked(name, operation="shipping", quantity=None, key="legacy"):
        """Record only ship successes independently checked by the remainder scenario."""
        reply = t.http(name, operation, quantity, key)
        if operation == "ship" and reply[0] == 200:
            successful.append(reply[1]["remaining"])
        return reply

    subprocess.run(["docker", "exec", customer, "touch", "/tmp/ack"], check=True)
    observed = scenario(host, variant, seed, runtime=runtime, http=tracked)
    rows = attempts(customer)
    expect("remainder/customer", sorted(inspect(rows)), sorted(successful))
    expect("remainder/commit-count", sum(row["fresh"] for row in rows), len(successful))
    return dict(seed=seed, variant=variant, checks=len(observed["checks"]), customerCommits=len(successful))


def qualify(arm, parent, work, cumulative):
    """Compile once, then run each schedule on its own cold restore."""
    native = arm == "alchemy"
    runtime = t.NODE if native else t.DOTNET
    seed = parent if native else HERE.parent / "remainder/evidence" / arm
    checkpoint = t.read_json(seed / "checkpoint.json")
    env = dict(t.POSTGRES_ENV if native else {}, SHIPMENT_WEBHOOK=URL)
    options = dict(image=checkpoint["image"]) if native else {}
    result = dict(source=t.digest(work), database=checkpoint["databaseSha256"], schedules=[])
    with t.compiled_host(work, runtime=runtime, environment=env, **options) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        for case in ["rollback", "delivery", *(SCHEDULES if cumulative else ())]:
            with t.carried_database(host, seed / "database.dump", result["database"]) as db:
                if native:
                    command(host, *runtime.program, "--migrate")
                elif arm == "conventional":
                    command(host, "dotnet", DLL, "--migrate-only=true")
                else:
                    sql(db, (HERE.parent / "remainder/repairs/cohesive.sql").read_text())
                with external_service(host, HERE / "receiver.py", 8184) as customer:
                    if case == "rollback":
                        rollback(host, db, customer, arm, runtime)
                        result["rollback"] = "witnessed, unchanged and silent"
                    elif case == "delivery":
                        result["delivery"] = exercise(host, customer, runtime)
                    else:
                        result["schedules"].append(inherited(host, customer, runtime, *case))
    return dict(kind="passed", **result)


def upgrade(previous, current):
    """Require the SDK sender to recover the frozen manual sender's two pending events."""
    prior = t.digest(previous)
    if prior != t.read_json(HERE / "results.json")["references"]["cohesive"]["source"]:
        raise ValueError("Expected the original W1 Cohesive application")
    seed = HERE.parent / "remainder/evidence/cohesive"
    database = t.read_json(seed / "checkpoint.json")["databaseSha256"]
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "work"
        shutil.copytree(current, staged)
        shutil.copytree(previous, staged / "original")
        with t.compiled_host(staged, environment=dict(SHIPMENT_WEBHOOK=URL)) as (host, build):
            if not build.returncode:
                build = command(host, "dotnet", "build", str(Path("original") / t.PROJECT),
                                "-m:1", "-p:RestoreLockedMode=true", check=False)
            if build.returncode:
                return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
            with t.carried_database(host, seed / "database.dump", database) as db:
                sql(db, (HERE.parent / "remainder/repairs/cohesive.sql").read_text())
                with external_service(host, HERE / "receiver.py", 8184) as customer:
                    delivery = exercise(host, customer, t.DOTNET, first_dll="original/" + DLL)
    return dict(kind="passed", previous=prior, replacement=t.digest(current),
                database=database, delivery=delivery)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--focused", action="store_true")
    parser.add_argument("--upgrade-from", type=Path, help="Run just the manual-to-SDK delivery scenario")
    args = parser.parse_args()
    if args.upgrade_from and (args.arm != "cohesive" or args.focused):
        parser.error("--upgrade-from requires cohesive and excludes --focused")
    try:
        if args.upgrade_from:
            report = upgrade(args.upgrade_from.resolve(), args.work.resolve())
        else:
            report = qualify(args.arm, args.parent.resolve(), args.work.resolve(), not args.focused)
    except WrongObservation as error:
        report = error.result
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        report = dict(kind="setup", detail=str(error), stderr=str(getattr(error, "stderr", ""))[-900:])
    t.record(args.output, report)
    print(report)
    raise SystemExit(report["kind"] != "passed")
