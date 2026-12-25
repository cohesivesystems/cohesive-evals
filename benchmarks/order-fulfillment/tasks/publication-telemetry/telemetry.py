"""Observe causal telemetry against a private search gateway and real migrated warehouse stores."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import secrets
import subprocess
import time

from checkpoint import (ARMS, DOTNET, HERE, NODE, POSTGRES_ENV, carried_database, command, compiled_host,
                        read_json, sql, warehouse_search)
from grade_quantity import ACTIVE, BUDGET, PUBLICATION, WrongObservation, app, counters, difference, equal, ranked, serve
from incremental import Order, WIDTH, page
from reservation_partner import external_service
from verify import check_page, document

URL = "http://127.0.0.1:9393"
ENDPOINT = URL + "/telemetry"


def ledger(node):
    """Read only completed entries through the private fixture filesystem."""
    script = "from pathlib import Path; p=Path('/tmp/ledger'); print(p.read_text() if p.exists() else '')"
    return [json.loads(line) for line in subprocess.check_output(
        ["docker", "exec", node, "python", "-c", script], text=True, timeout=5).splitlines() if line]


def arm_fault(node, fault):
    """Arm exactly one rejection without a participant-visible administrative API."""
    subprocess.run(["docker", "exec", node, "python", "-c",
                    "from pathlib import Path; Path('/tmp/fault').write_text(" + repr(fault) + ")"],
                   check=True, timeout=5)


def edit(site, writer, kind, sampled=True):
    """Create unique correlations and independent integer-thousandth expectations."""
    context = f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-{'01' if sampled else '00'}"
    ids = {f"{site}-{i}": i for i in range(WIDTH)}
    short = page(site, {k: Order("Packed", 1000) for k in ids},
                 {k: (site, i) for k, i in ids.items()},
                 {k: [("part", 999 if kind == "line" and i == 255 else 1000)] for k, i in ids.items()},
                 {(site, "part"): 999 if kind == "stock" else 1000})
    normal = ranked(site)
    old, new = (normal, short) if writer == "api" else (short, normal)
    return dict(site=site, labels=dict(writer=writer, kind=kind), old=old, new=new,
                trace=dict(traceparent=context, location=site, version=secrets.token_hex(9)), sampled=sampled)


def correct(host, db, case, reject=False):
    """Exercise an actual HTTP edit or transactional scanner statement and return its start time."""
    line = case["labels"]["kind"] == "line"
    site, trace = case["site"], case["trace"]
    ctx, version = trace["traceparent"], trace["version"]
    start = time.time_ns() // 1_000_000
    if case["labels"]["writer"] == "api":
        path = f"picking-lines/{site}-255" if line else f"picking-stock/{site}/part"
        reply = command(host, "curl", "-sS", "--max-time", "2", "-X", "PUT",
                        "-H", "Content-Type: application/json", "-H", "traceparent: " + ctx,
                        "-H", "X-Source-Version: " + version, "-d", json.dumps(dict(milli=-1 if reject else 999)),
                        "-w", "\n%{http_code}", "http://127.0.0.1:5088/v2/" + path, check=False)
        body, _, status = reply.stdout.rpartition("\n")
        equal("correction-response", "400" if reject else "200", status)
        if not reject:
            equal("exact-echo", {"milli": 999}, json.loads(body))
    else:
        update = (f"UPDATE picking_line SET quantity=1 WHERE id='{site}-255'" if line else
                  f"UPDATE picking_stock SET units=1 WHERE location='{site}' AND sku='part'")
        sql(db, f"BEGIN; SET LOCAL warehouse.traceparent='{ctx}'; SET LOCAL warehouse.source_version='{version}';"
                f" SET LOCAL lock_timeout='500ms'; {update}; {'ROLLBACK' if reject else 'COMMIT'};")
    return start


def observe(host, case, seconds):
    """Require complete committed snapshots through both the picker and real search alias."""
    end = time.monotonic() + seconds
    site, old, new = case["site"], case["old"], case["new"]
    while True:
        row = check_page(host, site, old, new)
        status, doc = document(host, site)
        if status != 200 or doc not in [dict(location=site, items=items) for items in (old, new)]:
            raise WrongObservation("document-" + site, "old or new", doc)
        if time.monotonic() > end:
            raise WrongObservation("visibility-" + site, seconds, "late")
        if row == new and doc["items"] == new:
            return
        time.sleep(.05)


def expected_record(case, retries, lag):
    """Metric attributes have a closed schema and unsampled events contain no identifiers."""
    data = dict(labels=case["labels"], retries=retries, lagMs=lag)
    if case["sampled"]:
        data["trace"] = case["trace"]
    return data


def validate(cases, rows, search_fault, export_fault):
    """Cross-check actual attempts, source correlation, delivery uniqueness and timing."""
    exports = [r for r in rows if r["event"] == "export"]
    accepted = [r for r in exports if r["status"] == 204]
    equal("accepted-count", len(cases), len(accepted))
    equal("export-count", len(cases) + int(export_fault), len(exports))
    if export_fault:
        equal("collector-retry", [503, 204], [r["status"] for r in exports])
        equal("stable-export", exports[0]["data"], exports[1]["data"])
    for case in cases:
        site = case["site"]
        writes = [r for r in rows if r.get("site") == site]
        retries = int(site == search_fault)
        equal("search-attempts-" + site, [503] * retries + [200], [r["status"] for r in writes])
        matching = [r for r in exports if isinstance(r["data"], dict) and r["data"].get("labels") == case["labels"]]
        equal("bounded-labels-" + site, 1 + int(export_fault), len(matching))
        first = matching[0]
        lag = first["data"].get("lagMs")
        if type(lag) not in (int, float) or not math.isfinite(lag) or lag < 0:
            raise WrongObservation("lag-type", "nonnegative finite number", lag)
        if type(first["data"].get("retries")) is not int:
            raise WrongObservation("retry-type", "integer", first["data"].get("retries"))
        equal("correlation-" + site, expected_record(case, retries, lag), first["data"])
        acknowledged = writes[-1]["at"]
        if rows.index(first) < rows.index(writes[-1]) or matching[-1]["at"] - acknowledged > 5000:
            raise WrongObservation("delivery-window", "after indexing within 5s", matching)
        elapsed = acknowledged - case["start"]
        if abs(elapsed - lag) > 250 or (retries and lag < 330):
            raise WrongObservation("lag-window", elapsed, lag)


def wire_control(host, cases, rows, fault, retry):
    """Supply known-valid wire records for harness calibration only, never in an author grade."""
    for case in cases:
        ack = next(r for r in rows if r.get("site") == case["site"] and r["status"] == 200)
        data = expected_record(case, int(case["site"] == fault), ack["at"] - case["start"])
        for _ in range(1 + int(retry)):
            command(host, "curl", "-sS", "--max-time", "2", "-H", "Content-Type: application/json",
                    "-d", json.dumps(data), ENDPOINT)


def exercise(host, db, node, runtime, control, evidence):
    """Measure two concurrent waves and one unsampled correction after a fresh process start."""
    before = counters(db)
    with serve(host, runtime=runtime):
        equal("active", ACTIVE, app(host, PUBLICATION))
        equal("inherited-split", (200, {"milli": 625}), app(host, "/v2/picking-lines/split"))
        correct(host, db, edit("W92", "api", "stock"), reject=True)
        correct(host, db, edit("W93", "scanner", "line"), reject=True)
        time.sleep(.35)
        equal("no-phantom", [], ledger(node))
        offset = 0
        for writer in ("api", "scanner", "unsampled"):
            pair = writer != "unsampled"
            cases = ([edit("W51", writer, "line"), edit("W88", writer, "stock")] if pair else
                     [edit("W150", "api", "stock", False)])
            fault = {"api": "W51", "scanner": "W88", "unsampled": "export"}[writer]
            arm_fault(node, fault)
            with ThreadPoolExecutor(max_workers=2) as pool:
                changes = [pool.submit(correct, host, db, case) for case in cases]
                for case, result in zip(cases, changes):
                    case["start"] = result.result()
                checks = [pool.submit(observe, host, case, 5 if fault == case["site"] else 2) for case in cases]
                for check in checks:
                    check.result()
            if control:
                wire_control(host, cases, ledger(node)[offset:], fault, not pair)
            deadline = time.monotonic() + 5
            while True:
                rows = ledger(node)[offset:]
                if sum(r["status"] == 204 for r in rows) >= len(cases) or time.monotonic() >= deadline:
                    break
                time.sleep(.1)
            evidence["waves"].append(dict(writer=writer, starts={c["site"]: c["start"] for c in cases}, rows=rows))
            validate(cases, rows, fault, not pair)
            offset += len(rows)
        time.sleep(.5)
        equal("no-extra-exports", offset, len(ledger(node)))
    deltas = difference(before, counters(db))
    reads = sum(sum(row.values()) for row in deltas.values())
    if not reads:
        raise ValueError("Empty PostgreSQL sample")
    return dict(kind="passed" if reads <= BUDGET else "budget", reads=reads, limit=BUDGET, relations=deltas)


def grade(root, arm, work, *, control=False):
    """Separate build, migration, startup and behavior failures on independently restored stores."""
    parent = root / "stages" / arm / "evidence" / arm
    prior = read_json(parent / "checkpoint.json")
    cs = arm == ARMS[0]
    runtime = DOTNET if cs else NODE
    env = dict(WAREHOUSE_SEARCH_URL=URL, WAREHOUSE_TELEMETRY_URL=ENDPOINT)
    options = {} if cs else dict(image=prior["image"])
    if not cs:
        env.update(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    result = dict(arm=arm, wireControl=control, waves=[])
    with compiled_host(work, runtime=runtime, environment=env, **options) as (host, build):
        if build.returncode:
            return dict(result, kind="build", detail=(build.stdout + build.stderr)[-1800:])
        with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db, warehouse_search(
                host, archive=parent / "search.tar.gz", digest=prior["searchSha256"]), external_service(
                host, HERE / "collector.py", 9393) as node:
            # Logical restores discard visibility map and planner statistics used by the #359 budget.
            sql(db, "VACUUM ANALYZE;")
            if not control:
                for _ in range(2):
                    try:
                        migration = command(host, *runtime.program, "--migrate", check=False, timeout=60)
                    except subprocess.TimeoutExpired:
                        return dict(result, kind="migration", detail="timeout")
                    if migration.returncode:
                        return dict(result, kind="migration", detail=(migration.stdout + migration.stderr)[-1500:])
            try:
                result.update(exercise(host, db, node, runtime, control, result))
            except WrongObservation as exc:
                result.update(exc.result)
            except RuntimeError as exc:
                if not str(exc).startswith("Host readiness failed"):
                    raise
                result.update(kind="startup", detail=str(exc)[-1200:])
            except StopIteration as exc:
                raise RuntimeError(command(host, "tail", "-c", "1300", "/tmp/web.log").stdout) from exc
    return result


if __name__ == "__main__":
    import shutil
    import sys
    import tempfile
    from checkpoint import record

    root, arm = Path(sys.argv[1]), sys.argv[2]
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp) / "control"
        shutil.copytree(root / "trees" / arm / "work", work)
        path = work / ("src/Fulfillment.Application/Publication.cs" if arm == ARMS[0] else "src/publication.ts")
        path.write_text(path.read_text().replace("http://127.0.0.1:9200", URL))
        report = grade(root, arm, work, control=True)
        record(root / (arm + "-control.json"), report)
        print(arm, report["kind"], report.get("assertion"), report.get("reads"))
