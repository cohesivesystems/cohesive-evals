"""Reject a real database commit after the stock credit and verify cancellation can safely be retried."""
import argparse
import json
from pathlib import Path
import subprocess

from grade import balance, carried_database, compiled_host, get, http, serve
from oracle import Ledger, apply


def sql(database, statement):
    """Execute evaluator-owned SQL against this disposable restored fixture."""
    subprocess.run(["docker", "exec", "-i", database, "psql", "-U", "postgres", "-d", "orders",
                    "-v", "ON_ERROR_STOP=1"], input=statement, text=True, check=True, stdout=subprocess.DEVNULL)


def scalar(db, statement):
    """Read a single trusted diagnostic cell independently of the worker's HTTP process."""
    return subprocess.check_output(["docker","exec",db,"psql","-U","postgres","-d","orders","-At","-c",statement],
                                   text=True).strip()


def verify(work, archive, arm, migration=None):
    """Inject a deferred constraint failure at commit, restart and compare all public observations."""
    digest = json.loads((archive / "checkpoint.json").read_text())["databaseSha256"]
    table = "inventory" if arm == "conventional" else "cohesive_inventory"
    initial = Ledger()
    final = apply(initial, "cancel")[1]
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, archive / "database.dump", digest) as db:
            if migration:
                sql(db, migration.read_text())
            with serve(host):
                sql(db, f"""
                    CREATE FUNCTION reject_test_credit() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN RAISE EXCEPTION 'injected stock-credit commit failure'; END; $$;
                    CREATE CONSTRAINT TRIGGER reject_test_credit AFTER UPDATE ON {table}
                        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.available > OLD.available)
                        EXECUTE FUNCTION reject_test_credit();
                """)
                failed, _ = http(host, "cancel-remainder")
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
                sql(db, f"DROP TRIGGER reject_test_credit ON {table};")
                for _ in range(2):
                    reply = http(host, "cancel-remainder")
                    if reply != (200, balance(final)):
                        raise AssertionError(reply)
                    observe(final)
    return dict(injected="deferred stock credit rejection at commit", responseStatus=failed,
                afterRestart=balance(initial), availableAfterRestart=initial.available,
                afterRetryAndDuplicate=balance(final), availableAfterRetryAndDuplicate=final.available)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sql", type=Path)
    args = parser.parse_args()
    result = verify(args.work.resolve(), Path(__file__).parent / "evidence" / args.arm, args.arm, args.sql)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
