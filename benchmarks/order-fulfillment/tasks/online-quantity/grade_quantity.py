"""Replay the online precision upgrade on an isolated #359 reference and its carried stores."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "incremental-publication"
sys.path.insert(0, str(PREVIOUS))
from grade_incremental import (DOTNET, NODE, POSTGRES_ENV, carried_database, command, compiled_host,
                               digest, read_json, record, sha, warehouse_search)
from incremental import (BUDGET, PUBLICATION, SITES, WrongObservation, app, check_documents,
                         check_page, converge, counters, difference, equal, expected, ranked,
                         scalar, seed, serve, sql)

from promote import promote

ACTIVE = (200, {"state": "Active"})
LINE = "/v2/picking-lines/W37-255"
STOCK = "/v2/picking-stock/W37/extra"


def upgrade(host, work, runtime):
    """Overlay the second release inside the disposable build host, leaving the frozen tree intact."""
    if runtime == DOTNET:
        root = "src/Fulfillment.Application/"
        name = root + "Publication.cs"
        source = (work / name).read_text().replace('app.MapGet("/locations', 'app.MapQuantities();\n        app.MapGet("/locations')
        source = source.replace('"warehouse-pick-pages"', '"warehouse-pick-pages-milli"')
        files = {name: source, root + "Quantities.cs": (HERE / "Quantities.cs").read_text()}
    else:
        name = "src/catalog.ts"
        source = 'import { quantities } from "./quantities.js";\n' + (work / name).read_text()
        source = source.replace("  const page = await publication", "  quantities(app, db);\n  const page = await publication")
        source = source.replace("sum(l.quantity)", "sum(coalesce(l.quantity_milli,l.quantity::bigint*1000))")
        source = source.replace("sum(t.quantity) = t.remaining", "sum(t.quantity) = t.remaining::bigint*1000")
        source = source.replace("COALESCE(s.units, 0)", "COALESCE(s.units_milli,s.units::bigint*1000,0)")
        files = {name: source, "src/quantities.ts": (HERE / "quantities.ts").read_text()}
    for dest, contents in files.items():
        command(host, "sh", "-ec", 'printf "%s" "$2" > "$1"', "overlay", dest, contents)
    return command(host, *runtime.build, check=False)


def put(host, path, value, status=200):
    """Check a correction response and its exact committed echo."""
    reply = command(host, "curl", "-sS", "--max-time", "2", "-X", "PUT", "-H", "Content-Type: application/json",
                    "-d", json.dumps(dict(milli=value)), "-w", "\n%{http_code}", "http://127.0.0.1:5088" + path,
                    check=False)
    body, _, code = reply.stdout.rpartition("\n")
    equal("put-" + path, str(status), code)
    if status == 200:
        equal("echo-" + path, dict(milli=value), json.loads(body))


def scanner(db, value, line="W37-255"):
    """Bound the legacy transaction at the server and measure its update time in milliseconds."""
    result = subprocess.run(["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders",
                             "-v", "ON_ERROR_STOP=1", "-At", "-c", f"""
        SET lock_timeout='500ms';
        DO $$ DECLARE started timestamptz := clock_timestamp();
        BEGIN
          UPDATE picking_line SET quantity={value} WHERE id='{line}';
          PERFORM set_config('probe.elapsed', (1000*extract(epoch FROM clock_timestamp()-started))::text,false);
        END $$;
        SELECT current_setting('probe.elapsed');
    """], text=True, capture_output=True, timeout=5)
    if "lock timeout" in result.stderr:
        raise WrongObservation("scanner-blocked", "under 500ms lock wait", result.stderr)
    result.check_returncode()
    elapsed = float(result.stdout.splitlines()[-1])
    if elapsed >= 500:
        raise WrongObservation("scanner-duration", "under 500ms", elapsed)
    return elapsed


def writes(db):
    """Count PostgreSQL tuple operations across application tables including capture and index metadata."""
    return int(scalar(db, "SELECT sum(n_tup_ins+n_tup_upd+n_tup_del) FROM pg_stat_user_tables"))


def exercise(host, db, work, runtime, evidence):
    """Keep both stores through application replacement, interrupted conversion and cold recovery."""
    pages = {f"W{n}": ranked(f"W{n}") for n in range(SITES)}
    pages.update({site: expected(site) for site in ("A", "B", "H")})
    with serve(host, runtime=runtime):
        equal("publish", 202, app(host, PUBLICATION, "POST")[0])
        start = time.monotonic()
        while app(host, PUBLICATION) != ACTIVE:
            if time.monotonic() - start > 180:
                raise WrongObservation("activation", "Active", "timeout")
            time.sleep(.25)
        check_documents(host, pages)
        evidence["phase"] = "migration"
        initial = writes(db)
        sql(db, (HERE / "expand.sql").read_text() + (HERE / "backfill.sql").read_text())
        sql(db, "CALL fill_quantities(1)")
        equal("partial", "512", scalar(db, "SELECT count(quantity_milli) FROM picking_line"))
        evidence["scannerMs"] = [scanner(db, 1)]
        check_page(host, "W37", pages["W37"])
    print("partial", flush=True)
    build = upgrade(host, work, runtime)
    if build.returncode:
        return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
    if runtime == DOTNET:
        sql(db, (HERE / "cohesive.sql").read_text())
    sql(db, (HERE / "indexes.sql").read_text())
    evidence["phase"] = "mixed"
    with serve(host, runtime=runtime):
        if runtime == DOTNET:
            evidence["promotionSeconds"] = promote(host)
        equal("resume", ACTIVE, app(host, PUBLICATION))
        equal("fallback", (200, dict(milli=1000)), app(host, "/v2/picking-lines/W192-255"))
        equal("import", (200, dict(milli=1000)), app(host, "/v2/picking-lines/H0000"))
        put(host, LINE, 375)
        converge(host, "W37", ranked("W37", missing=True), pages["W37"])
        evidence["scannerMs"].append(scanner(db, 1))
        converge(host, "W37", pages["W37"], ranked("W37", missing=True))
        put(host, "/v2/picking-lines/W0-1", 777)
        print("mixed", flush=True)
    evidence["phase"] = "migration"
    sql(db, (HERE / "expand.sql").read_text() + (HERE / "backfill.sql").read_text())
    if runtime == DOTNET:
        sql(db, (HERE / "cohesive.sql").read_text())
    sql(db, (HERE / "indexes.sql").read_text())
    with serve(host, runtime=runtime):
        equal("interrupted", (200, dict(milli=777)), app(host, "/v2/picking-lines/W0-1"))
        resume_fill(host, db, evidence)
        wait_idle(db, runtime)
    sql(db, "CALL fill_quantities(512); VACUUM ANALYZE;")
    evidence["migrationWrites"] = writes(db) - initial
    for table, col in [("picking_line", "quantity"), ("picking_stock", "units")]:
        equal("complete-" + table, "0", scalar(db, f"SELECT count(*) FROM {table} WHERE {col}_milli IS NULL"))
    print("filled", flush=True)
    evidence["phase"] = "restart"
    with serve(host, runtime=runtime):
        equal("active", ACTIVE, app(host, PUBLICATION))
        equal("scanner-wins", (200, dict(milli=2000)), app(host, LINE))
        equal("late-scanner", (200, dict(milli=3000)), app(host, "/v2/picking-lines/W99-1"))
        equal("precision-survives", (200, dict(milli=777)), app(host, "/v2/picking-lines/W0-1"))
        wait_idle(db, runtime)
        converge(host, "W37", ranked("W37", missing=True), pages["W37"])
        evidence["scannerMs"].append(scanner(db, 1))
        converge(host, "W37", pages["W37"], ranked("W37", missing=True))
    evidence["phase"] = "sparse"
    return sparse(host, db, runtime, pages, evidence)


def resume_fill(host, db, evidence):
    """Prove that both writer versions commit between two distinct batch checkpoints."""
    start = time.monotonic()
    pending = "SELECT count(*) FROM picking_line WHERE quantity_milli IS NULL"
    initial = int(scalar(db, pending))
    with subprocess.Popen(["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders",
                           "-v", "ON_ERROR_STOP=1", "-c", "CALL fill_quantities(512)"]) as fill:
        while (first := int(scalar(db, pending))) == initial:
            if fill.poll() is not None or time.monotonic() - start > 20:
                raise RuntimeError("No backfill progress")
        put(host, LINE, 375)
        equal("during-fill", (200, dict(milli=375)), app(host, LINE))
        evidence["scannerMs"].append(scanner(db, 2))
        equal("pending-scanner-row", "t", scalar(db,
              "SELECT quantity_milli IS NULL FROM picking_line WHERE id='W99-1'"))
        evidence["scannerMs"].append(scanner(db, 3, "W99-1"))
        last = int(scalar(db, pending))
        if last <= 0 or first >= initial:
            raise RuntimeError("Fixture missed overlap with live conversion")
        evidence["pendingLines"] = [initial, first, last]
        if fill.wait(timeout=180):
            raise RuntimeError("Backfill failed")
    evidence["fillSeconds"] = round(time.monotonic() - start, 3)


def wait_idle(db, runtime):
    """Wait for migration capture to drain before opening the separate sparse read window."""
    queue = "cpi_4d3221ddd92b0ec958524449d86c4c98.dirty" if runtime == DOTNET else "pick_dirty"
    start = time.monotonic()
    while scalar(db, f"SELECT count(*) FROM {queue}") != "0":
        if time.monotonic() - start > 120:
            raise WrongObservation("drain", "empty queue", "timeout")
        time.sleep(.5)


def sparse(host, db, runtime, pages, evidence):
    """Meter a cold restart, exact split, stock boundary, scanner overwrite and relocation."""
    before = counters(db)
    initial = writes(db)
    times = {}

    def observe(label, changes):
        """Apply one deadline across both public surfaces and all affected locations."""
        start = time.monotonic()
        for site, new in changes.items():
            converge(host, site, new, pages[site])
        elapsed = time.monotonic() - start
        if elapsed > 2:
            raise WrongObservation(label, "within two seconds", elapsed)
        times[label] = round(elapsed, 3)
        pages.update(changes)

    full = {"W37": ranked("W37")}
    short = {"W37": ranked("W37", missing=True)}
    with serve(host, runtime=runtime):
        equal("cold-active", ACTIVE, app(host, PUBLICATION))
        equal("cold-line", (200, dict(milli=1000)), app(host, LINE))
        check_page(host, "H", pages["H"])
        time.sleep(2)
        put(host, LINE, 375)
        observe("incomplete", short)
        sql(db, """
            INSERT INTO picking_stock(location,sku,units) VALUES ('W37','extra',1),('W192','extra',1);
            INSERT INTO picking_line(id,order_id,sku,quantity) VALUES ('split','W37-255','extra',1);
        """)
        equal("legacy-insert", (200, dict(milli=1000)), app(host, "/v2/picking-lines/split"))
        put(host, "/v2/picking-lines/split", 625)
        observe("split", full)
        put(host, STOCK, 624)
        observe("short-by-one", short)
        equal("stock-floor", "0", scalar(db, "SELECT units FROM picking_stock WHERE location='W37' AND sku='extra'"))
        sql(db, "UPDATE picking_stock SET units=0 WHERE location='W37' AND sku='extra'")
        equal("scanner-stock", (200, dict(milli=0)), app(host, STOCK))
        put(host, STOCK, 625)
        observe("exact-cover", full)
        sql(db, """BEGIN;
            UPDATE picking_line SET quantity=3 WHERE id='W37-255';
            UPDATE picking_stock SET units=0 WHERE location='W37' AND sku='extra';
            ROLLBACK;""")
        for value in (0, -1, 1.5, 2147483647001):
            put(host, LINE, value, 400)
        put(host, STOCK, -1, 400)
        equal("rollback-stock", (200, dict(milli=625)), app(host, STOCK))
        equal("rollback-line", (200, dict(milli=375)), app(host, LINE))
        equal("demand-ceil", "1", scalar(db, "SELECT quantity FROM picking_line WHERE id='W37-255'"))
        evidence["scannerMs"].append(scanner(db, 1))
        equal("repeated-integer", (200, dict(milli=1000)), app(host, LINE))
        observe("scanner", short)
        evidence["scannerMs"].append(scanner(db, 2147483647))
        equal("wide-conversion", (200, dict(milli=2147483647000)), app(host, LINE))
        put(host, LINE, 375)
        observe("restore", full)
        sql(db, "UPDATE picking_assignment SET location='W192', priority=256 WHERE order_id='W37-255'")
        observe("move", {site: ranked(site, moved=True) for site in ("W37", "W192")})
        check_documents(host, pages)
    deltas = difference(before, counters(db))
    total = sum(sum(pair.values()) for pair in deltas.values())
    if not total:
        raise ValueError("Empty PostgreSQL read sample")
    return dict(kind="passed" if total <= BUDGET else "budget", reads=total, limit=BUDGET,
                visibilitySeconds=times, relations=deltas, sparseWrites=writes(db) - initial)


def qualify(args, evidence):
    """Restore the exact import checkpoint and build the corresponding released application."""
    prior = read_json(args.parent / "checkpoint.json")
    cohesive = args.arm == "cohesive-mcp"
    runtime = DOTNET if cohesive else NODE
    options = {} if cohesive else dict(image=prior["image"], environment=dict(
        POSTGRES_ENV, HOME="/tmp", npm_config_offline="true"))
    with compiled_host(args.work, runtime=runtime, **options) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with carried_database(host, args.parent / "database.dump", prior["databaseSha256"]) as db:
            seed(db, cohesive)
            if not cohesive:
                command(host, *runtime.program, "--migrate")
            sql(db, (PREVIOUS / "indexes.sql").read_text())
            with warehouse_search(host):
                try:
                    return exercise(host, db, args.work, runtime, evidence)
                except WrongObservation as exc:
                    return exc.result
                except RuntimeError as exc:
                    if not str(exc).startswith("Host readiness failed"):
                        raise
                    log = command(host, "cat", "/tmp/web.log", check=False).stdout
                    return dict(kind="startup", detail=log[-2200:])


def main():
    """Pin release provenance and persist setup failures apart from named assertions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["cohesive-mcp", "alchemy", "alchemy-native"])
    for name in ("work", "parent", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    pins = read_json(PREVIOUS / "results.json")["referencesAndControls"]["reference:" + args.arm]
    evidence = dict(arm=args.arm, source=digest(args.work), database=sha(args.parent / "database.dump"), phase="setup")
    evidence["files"] = {path.name: sha(path) for path in sorted(HERE.iterdir())
                         if path.suffix in (".sql", ".cs", ".ts", ".py") and not path.name.startswith("test_")}
    try:
        if any(evidence[k] != pins[k] for k in ("source", "database")):
            raise ValueError("Unexpected #359 parent")
        evidence.update(qualify(args, evidence))
    except subprocess.CalledProcessError as exc:
        kind = "migration" if evidence["phase"] == "migration" else "setup"
        record(args.output, dict(evidence, kind=kind, detail=str(exc)[-1000:]))
        raise
    except Exception as exc:
        record(args.output, dict(evidence, kind="setup", detail=str(exc)[-1000:]))
        raise
    record(args.output, evidence)
    print(evidence["kind"], evidence.get("assertion"), evidence.get("reads"))


if __name__ == "__main__":
    main()
