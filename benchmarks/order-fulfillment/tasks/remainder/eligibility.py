"""Exercise unsupported reservation counts, invalid lifecycle states and public balance reads on older rows."""
import argparse
import json
from pathlib import Path

from grade import DLL, WrongObservation, carried_database, command, compiled_host, get, http, serve
from rollback import sql


def controls():
    """Return the same four reservation and lifecycle controls for any storage adapter."""
    fixtures = (("zero", 0), ("two", 2), ("unpacked", 1), ("finished", 1))
    seed = dict(orders=[dict(id=key, status="Packed", remaining=2) for key, _ in fixtures],
                inventory=[dict(sku="control", available=11)],
                reservations=[dict(id=f"{key}-{i}", orderId=key, sku="control", quantity=2)
                              for key, count in fixtures for i in range(count)])
    return fixtures, seed


def check(host, fixtures, *, http=http, get=get):
    """Exercise the public eligibility contract against an already running service."""
    checks = []

    def equal(label, actual, expected):
        """Fail with the public observation and retain each successful named obligation."""
        if actual != expected:
            raise WrongObservation(label, expected, actual)
        checks.append(label)

    equal("missing-balance", get(host, "/orders/missing/reservation-balance")[0], 404)
    equal("unpack", http(host, "unpack", key="unpacked")[0], 200)
    equal("complete-shipment", http(host, "ship", 2, key="finished")[0], 200)
    for key, count in fixtures:
        before = http(host, key=key)
        equal(key+"/cancel", http(host, "cancel-remainder", key=key)[0], 409)
        equal(key+"/unchanged", http(host, key=key), before)
        status, body = get(host, f"/orders/{key}/reservation-balance")
        equal(key+"/balance", status, 409 if count != 1 else 200)
        if count == 1:
            shipped = 2 if key == "finished" else 0
            equal(key+"/ledger", body, dict(id=key, status="Shipped" if shipped else "Submitted",
                  shipped=shipped, cancelled=0, outstanding=2-shipped))
    equal("stock-preserved", get(host, "/inventory/control")[1]["available"], 11)
    return dict(checks=checks)


def verify(work, archive, migration=None):
    """Seed independent control rows without changing the carried order and assert stock is preserved."""
    checkpoint = json.loads((archive / "checkpoint.json").read_text())
    fixtures, seed = controls()
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, archive / "database.dump", checkpoint["databaseSha256"]) as db:
            if migration:
                sql(db, migration.read_text())
            command(host, "sh", "-ec", 'printf "%s" "$1" >/tmp/control.json', "sh", json.dumps(seed))
            command(host, "env", "FULFILLMENT_SETUP=1", "dotnet", DLL, "--seed", "/tmp/control.json")
            with serve(host):
                return check(host, fixtures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sql", type=Path)
    args = parser.parse_args()
    result = verify(args.work.resolve(), Path(__file__).parent / "evidence" / args.arm, args.sql)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
