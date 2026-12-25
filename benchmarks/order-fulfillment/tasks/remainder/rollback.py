"""Interrupt a cancellation at its second write or commit and check rollback, restart and retry."""
import argparse
import json
from pathlib import Path
import subprocess

from grade import WrongObservation, balance, carried_database, command, compiled_host, get, http, serve
from oracle import Ledger, apply


def sql(database, statement):
    """Execute evaluator-owned SQL against this disposable restored fixture."""
    subprocess.run(["docker", "exec", "-i", database, "psql", "-U", "postgres", "-d", "orders",
                    "-v", "ON_ERROR_STOP=1"], input=statement, text=True, check=True, stdout=subprocess.DEVNULL)


def scalar(db, statement):
    """Read a single trusted diagnostic cell independently of the worker's HTTP process."""
    return subprocess.check_output(["docker","exec",db,"psql","-U","postgres","-d","orders","-At","-c",statement],
                                   text=True).strip()


def commit_fault(arm):
    """Reject a stock credit at commit, after both writes have been attempted."""
    table = "inventory" if arm == "conventional" else "cohesive_inventory"
    return table, f"""
        CREATE FUNCTION reject_test_credit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'injected stock-credit commit failure'; END; $$;
        CREATE CONSTRAINT TRIGGER reject_test_credit AFTER UPDATE ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.available > OLD.available)
            EXECUTE FUNCTION reject_test_credit();
    """


def versions(db):
    """Read both native row versions independently, including changes invisible in public balances."""
    statement = """SELECT json_build_array(o.observation_version, i.observation_version)
                   FROM cohesive_orders o JOIN cohesive_inventory i USING (partition_key)
                   WHERE o.partition_key = 'local' AND o.order_id = 'legacy' AND i.sku = 'widget'"""
    return json.loads(scalar(db, statement))


def second_write_fault(arm):
    """Reject this implementation's second update only after its first change is visible."""
    if arm == "conventional":
        table = "orders"
        guard = "NEW.id = 'legacy' AND NEW.cancelled_remainder = 2"
        provisional = "SELECT 1 FROM inventory WHERE sku = 'widget' AND available = 9"
    else:
        table = "cohesive_inventory"
        guard = "NEW.partition_key = 'local' AND NEW.sku = 'widget' AND NEW.available = 9"
        provisional = """SELECT 1 FROM cohesive_orders WHERE partition_key = 'local'
                         AND order_id = 'legacy' AND cancelled_units = 2 AND remaining = 0"""
    # PostgreSQL sequences survive a rollback. is_called proves we reached the intended fault.
    return table, f"""
        CREATE SEQUENCE fault_witness;
        CREATE FUNCTION reject_test_credit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS ({provisional}) THEN
                PERFORM nextval('fault_witness');
                RAISE EXCEPTION 'injected failure after first cancellation write';
            END IF;
            RETURN NEW;
        END; $$;
        CREATE TRIGGER reject_test_credit BEFORE UPDATE ON {table}
            FOR EACH ROW WHEN ({guard}) EXECUTE FUNCTION reject_test_credit();
    """


def stale_writer(host):
    """Build the evaluator-owned SDK client separately, then return the winning HTTP response."""
    source = Path(__file__).parent / "stale-writer"
    command(host, "mkdir", "stale-writer")
    for name in ("Program.cs", "StaleWriter.csproj"):
        command(host, "sh", "-ec", 'printf "%s" "$1" > "$2"', "sh",
                (source / name).read_text(), "stale-writer/" + name)
    build = command(host, "dotnet", "build", "stale-writer", "-m:1", check=False)
    if build.returncode:
        raise RuntimeError(build.stdout + build.stderr)
    result = command(host, "dotnet", "stale-writer/bin/Debug/net10.0/StaleWriter.dll", check=False)
    if result.returncode == 42:
        raise WrongObservation("stale-order-write", "concurrency conflict", "accepted")
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return 200, json.loads(result.stdout)


def verify(work, archive, arm, migration=None, second_write=False):
    """Reject either the second write or the commit, restart, then check retry and duplicate."""
    digest = json.loads((archive / "checkpoint.json").read_text())["databaseSha256"]
    table, statement = second_write_fault(arm) if second_write else commit_fault(arm)
    check_versions = second_write and arm != "conventional"
    initial = Ledger()
    final = apply(initial, "cancel")[1]
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, archive / "database.dump", digest) as db:
            if migration:
                sql(db, migration.read_text())
            with serve(host):
                if check_versions:
                    before = versions(db)
                sql(db, statement)
                failed, _ = http(host, "cancel-remainder")
                if second_write and scalar(db, "SELECT is_called FROM fault_witness") != "t":
                    raise WrongObservation("fault-after-first-write", True, False)
                if failed < 500:
                    raise AssertionError(f"Failed commit unexpectedly returned {failed}")
            with serve(host):
                def observe(state):
                    """Check the order projection, stock credit and retained reservation at this point."""
                    expected = (200, balance(state))
                    actual = get(host, "/orders/legacy/reservation-balance")
                    if actual != expected:
                        raise AssertionError((actual, expected))
                    row = get(host, "/orders/legacy/details")[1]["reservations"]
                    sku = get(host, "/inventory/widget")[1]
                    if sku["available"] != state.available or row != [dict(id="res-legacy", sku="widget",
                            quantity=3, availableStock=state.available)]:
                        raise AssertionError((row, sku))
                observe(initial)
                if check_versions:
                    observed = versions(db)
                    if observed != before:
                        raise WrongObservation("versions-after-rollback", before, observed)
                sql(db, f"DROP TRIGGER reject_test_credit ON {table};")
                for attempt in range(2):
                    if attempt == 0 and second_write and arm != "conventional":
                        reply = stale_writer(host)
                    else:
                        reply = http(host, "cancel-remainder")
                    if reply != (200, balance(final)):
                        raise AssertionError(reply)
                    observe(final)
                    if check_versions:
                        expected = [version + 1 for version in before]
                        observed = versions(db)
                        if observed != expected:
                            raise WrongObservation(f"versions-after-attempt-{attempt + 1}", expected, observed)
    fault = f"before update of {table}" if second_write else "deferred stock credit rejection at commit"
    result = dict(injected=fault, responseStatus=failed,
                afterRestart=balance(initial), availableAfterRestart=initial.available,
                afterRetryAndDuplicate=balance(final), availableAfterRetryAndDuplicate=final.available)
    if second_write:
        result["provisionalWriteObserved"] = True
    if check_versions:
        result["staleOrderWrite"] = "ObservationConcurrencyConflictException"
        result["orderAndStockVersions"] = dict(before=before, afterRetryAndDuplicate=observed)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--second-write", action="store_true")
    args = parser.parse_args()
    result = verify(args.work.resolve(), Path(__file__).parent / "evidence" / args.arm, args.arm, args.sql, args.second_write)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
