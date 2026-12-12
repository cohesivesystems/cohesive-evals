"""Check the upgrade on an archived order and compare two read-only column admission gates."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from grade import WrongObservation, balance, carried_database, command, compiled_host, get, http, serve
from grade_release import CONNECTION, DLL
from oracle import Ledger, apply
from rollback import versions


def query(db, name, statement, *, readonly=False):
    """Run fixture SQL in a named disposable database. Connection or SQL errors fail setup."""
    args = ["docker", "exec", "-i"]
    if readonly:
        args.extend(["-e", "PGOPTIONS=-c default_transaction_read_only=on"])
    result = subprocess.run([*args, db, "psql", "-XqAt", "-U", "postgres", "-d", name, "-v",
                             "ON_ERROR_STOP=1"], input=statement, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def equal(label, actual, expected):
    """Raise a named behavioral failure when an independent observation differs."""
    if actual != expected:
        raise WrongObservation(label, expected, actual)


def admission(host, db, name, label, expected):
    """Compare the SDK and native SQL gates on the same database with writes disabled."""
    probe = command(host, "dotnet", "probe/bin/Debug/net10.0/Probe.dll", name, check=False)
    if probe.returncode not in (0, 2):
        raise RuntimeError(probe.stdout + probe.stderr)
    equal(label + "/sdk", (probe.returncode, probe.stdout.strip()), (0 if expected == "admitted" else 2, expected))
    native = query(db, name, (HERE / "native-check.sql").read_text(), readonly=True)
    equal(label + "/sql", native, expected)


def row(db):
    """Read every persisted order field, including the observation version."""
    return json.loads(query(db, "orders", """SELECT to_jsonb(o) FROM public.cohesive_orders o
        WHERE partition_key='local' AND order_id='legacy'""", readonly=True))


def qualify(work):
    """Build the locked host, restore the archived order, then exercise installation, retries and drift."""
    archive = HERE.parent / "evidence/cohesive"
    digest = json.loads((archive / "checkpoint.json").read_text())["databaseSha256"]
    migration = (HERE / "upgrade.sql").read_text()
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        command(host, "mkdir", "probe")
        for path in sorted((HERE / "probe").iterdir()):
            command(host, "sh", "-ec", 'printf "%s" "$1" > "$2"', "sh", path.read_text(), "probe/" + path.name)
        built = command(host, "dotnet", "build", "probe", "-m:1", check=False)
        if built.returncode:
            raise RuntimeError(built.stdout + built.stderr)
        with carried_database(host, archive / "database.dump", digest) as db:
            before = row(db)
            equal("v1/no-counter", "cancelled_units" in before, False)
            initial_versions = versions(db)
            equal("v1/order-stock-versions", initial_versions, [4, 0])
            admission(host, db, "orders", "v1", "postgres.schema.columnMismatch")
            equal("v1/validation-preserves-order", row(db), before)
            query(db, "orders", migration)
            admission(host, db, "orders", "upgraded", "admitted")
            upgraded = row(db)
            equal("upgrade/all-fields", upgraded, {**before, "cancelled_units": 0})
            query(db, "orders", migration)
            equal("repeat/all-fields", row(db), upgraded)
            initial = Ledger()
            status, final = apply(initial, "cancel")
            with serve(host):
                equal("upgrade/http-balance", get(host, "/orders/legacy/reservation-balance"), (200, balance(initial)))
                equal("cancel/http", http(host, "cancel-remainder"), (status, balance(final)))
            cancelled = row(db)
            equal("cancel/stored-counter", cancelled["cancelled_units"], 2)
            equal("cancel/versions", versions(db), [5, 1])
            query(db, "orders", migration)
            admission(host, db, "orders", "redeployed", "admitted")
            equal("redeploy/all-fields", row(db), cancelled)
            with serve(host):
                equal("duplicate/http", http(host, "cancel-remainder"), (200, balance(final)))
                stock = get(host, "/inventory/widget")[1]["available"]
                equal("duplicate/stock", stock, final.available)
            final_order = row(db)
            equal("duplicate/all-fields", final_order, cancelled)
            final_versions = versions(db)
            equal("duplicate/versions", final_versions, [5, 1])
            query(db, "orders", "CREATE DATABASE fresh")
            fresh = CONNECTION.replace("Database=orders", "Database=fresh")
            command(host, "sh", "-ec", 'printf "%s" "$1" > /tmp/seed.json', "sh", json.dumps(
                dict(orders=[dict(id="fresh", status="Packed")], inventory=[], reservations=[])))
            command(host, "env", "ConnectionStrings__Orders=" + fresh, "FULFILLMENT_SETUP=1",
                    "dotnet", DLL, "--seed=/tmp/seed.json")
            admission(host, db, "fresh", "fresh", "admitted")
            fresh_counter = query(db, "fresh", "SELECT cancelled_units FROM cohesive_orders WHERE order_id='fresh'")
            equal("fresh/counter", fresh_counter, "0")
            drift = qualify_drift(host, db, migration)
    return dict(kind="passed", databaseSha256=digest, applicationLockSha256=hashlib.sha256(
        (work / "src/Fulfillment.Application/packages.lock.json").read_bytes()).hexdigest(),
        legacyOrder=before, upgradedOrder=upgraded, afterRedeployAndDuplicate=final_order,
        stockAfterDuplicate=stock, versionsBefore=initial_versions, versionsAfter=final_versions,
        freshCounter=int(fresh_counter), drift=drift)


def column_snapshot(db, name):
    """Capture the native column and its checks to detect any silent rewrite on a rejected retry."""
    return query(db, name, """SELECT json_build_array(format_type(a.atttypid,a.atttypmod),
        a.attnotnull, pg_get_expr(d.adbin,d.adrelid),
        (SELECT json_agg(json_build_array(c.oid, pg_get_constraintdef(c.oid), c.convalidated) ORDER BY c.oid)
         FROM pg_constraint c WHERE c.conrelid=a.attrelid AND a.attnum=ANY(c.conkey)))
        FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attrelid='public.cohesive_orders'::regclass AND a.attname='cancelled_units'""", readonly=True)


def qualify_drift(host, db, migration):
    """Clone the clean installation for each fault. A deployment retry must leave the same drift observable."""
    check = query(db, "fresh", """SELECT quote_ident(conname) FROM pg_constraint
        WHERE conrelid='public.cohesive_orders'::regclass AND contype='c'
          AND pg_get_expr(conbin,conrelid)='(cancelled_units >= 0)'""")
    if not check:
        raise RuntimeError("Fresh order table has no counter check to perturb")
    cases = [
        ("wrong_type", "ALTER COLUMN cancelled_units TYPE bigint", "columnMismatch"),
        ("nullable", "ALTER COLUMN cancelled_units DROP NOT NULL", "columnMismatch"),
        ("no_default", "ALTER COLUMN cancelled_units DROP DEFAULT", "defaultMismatch"),
        ("wrong_default", "ALTER COLUMN cancelled_units SET DEFAULT 1", "defaultMismatch"),
        ("missing_check", f"DROP CONSTRAINT {check}", "checkMismatch"),
        ("weak_check", f"DROP CONSTRAINT {check}, ADD CHECK (cancelled_units >= -1)", "checkMismatch"),
        ("unvalidated", f"DROP CONSTRAINT {check}, ADD CHECK (cancelled_units >= 0) NOT VALID", "checkMismatch"),
    ]
    results = {}
    for name, change, diagnostic in cases:
        query(db, "orders", f"CREATE DATABASE {name} TEMPLATE fresh")
        query(db, name, "ALTER TABLE public.cohesive_orders " + change)
        code = "postgres.schema." + diagnostic
        original = column_snapshot(db, name)
        admission(host, db, name, name, code)
        query(db, name, migration)
        admission(host, db, name, name + "/retry", code)
        equal(name + "/drift-preserved", column_snapshot(db, name), original)
        results[name] = code
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = qualify(args.work.resolve())
    except WrongObservation as error:
        result = error.result
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error), stderr=getattr(error, "stderr", None))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    sys.exit(0 if result["kind"] == "passed" else 1)
