"""Exercise the G0 durability schedule inside the disconnected TypeScript grading host."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import secrets
from pathlib import Path
import subprocess
import sys
import time

from probe import NODE, POSTGRES_ENV, carried_database, command, compiled_host, get, poll, result, scalar, seed_for, serve, sql
from author_typescript import grade as release_grade
from author_session import temporal_service

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from durability import verify as protocol
from durability.pilot.capacity import CAPACITY, at_capacity, expect, request_for


class Client:
    """Send bounded loopback requests from inside Docker, preserving empty overflow bodies."""

    def __init__(self, host):
        """Bind requests to the isolated candidate container."""
        self.host = host

    def request_bytes(self, method, route, payload):
        """Only classify an actual disconnect as ambiguous admission."""
        reply = command(self.host, "curl", "-sS", "--max-time", "45", "-X", method, "-w", "\n%{http_code}",
                        "-H", "Content-Type: application/json", "-d", json.dumps(payload),
                        "http://127.0.0.1:5088" + route, check=False)
        if reply.returncode in (52, 56) and reply.stdout == "\n000":
            raise protocol.ConnectionDropped(reply.stderr)
        reply.check_returncode()
        body, status = reply.stdout.rsplit("\n", 1)
        return int(status), body.encode()

    def request(self, method, route, payload):
        """Return a decoded public reply for the shared pilot assertions."""
        status, body = self.request_bytes(method, route, payload)
        return status, json.loads(body) if body else None

    def post(self, payload):
        """Submit an intent without polling or retrying it."""
        return self.request("POST", "/fulfillment", payload)


def seed(point):
    """Use the same initial state for every G0 seed-capable runtime."""
    return dict(orders=[dict(id=key, status="Submitted" if key == "a" and point == "after-release"
                             else "Draft") for key in ("a", "b", "c", "untouched")],
                inventory=[dict(sku="stock", available=5), dict(sku="untouched", available=9)],
                reservations=[])


def intent(key, quantity):
    """Return a distinct operation on the common stock bucket."""
    return dict(requestId="request-" + key, orderId=key, sku="stock", quantity=quantity)


def receipt(reply):
    """Validate public identity before following a result URL."""
    status, value = reply
    expect(status, 202, "admission")
    expect(protocol.suite.valid_receipt(value), True, "valid receipt")
    return value


def kill(host):
    """Stop the current API and worker together without graceful shutdown."""
    command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def ledger(db, arm=None):
    """Read committed facts from a separate connection, including every reservation."""
    prefix = "cohesive_" if arm == "cohesive" else ""
    order_id = "order_id" if prefix else "id"
    return json.loads(scalar(db, f"""SELECT json_build_object(
        'available', (SELECT available FROM {prefix}inventory WHERE sku='stock'),
        'status', (SELECT status FROM {prefix}orders WHERE {order_id}='a'),
        'rows', (SELECT coalesce(json_agg(json_build_array(order_id,sku,quantity) ORDER BY order_id),'[]')
                 FROM {prefix}reservations))"""))


class UnobservedBoundary(RuntimeError):
    """The external observer could not establish that the requested crash point was reached."""


def barrier(host, db, point, marker, record, *, external=False):
    """Confirm the crash hook and the corresponding committed business state before killing."""
    def reached():
        """Check the marker without relying on any candidate log text."""
        return command(host, "test", "-f", marker, check=False).returncode == 0

    try:
        protocol.wait_until(reached, 30, point)
    except AssertionError as error:
        if external:
            raise UnobservedBoundary(f"Observer did not reach {point}") from error
        raise
    state = ledger(db, record.get("dotnet"))
    check_barrier(point, record, state)


def check_barrier(point, record, state):
    """Check physical facts at a parked worker, regardless of the storage adapter."""
    record["barrier"] = state
    # A separate poller may legally start work while the admission handler is
    # blocked after COMMIT. Its progress is observational at this boundary.
    if point == "after-admission-commit":
        return
    submitted = point in ("after-submit", "after-reservation", "before-result-commit", "after-release")
    reserved = point in ("after-reservation", "before-result-commit")
    debit = point in ("after-reserve", "after-submit") or reserved
    expect(state, dict(status="Submitted" if submitted else "Draft", available=2 if debit else 5,
                       rows=[["a", "stock", 3]] if reserved else []), "committed facts at " + point)


def verify_completion(client, db, request, original, record):
    """Poll before replay, challenge identity and verify follow-up work and physical conservation."""
    host = client.host
    check_completion(client, request, original, record, read=lambda path: get(host, path),
                     poll=lambda url: result(host, url), facts=lambda: ledger(db, record.get("dotnet")),
                     order_limit=not record.get("dotnet"))
    kill(host)


def check_completion(client, request, original, record, *, read, poll, facts, order_limit=False):
    """Apply the same replay, conflict, follow-up and conservation assertions to each host."""
    terminal = record["point"] == "terminal-failure"
    reject = record["point"] == "after-release"
    expected = (200, dict(status="Submitted", outcome="ReservedAndSubmitted"))
    if terminal:
        expected = (500, {"code": "ExecutionFailed"})
    elif reject:
        expected = (200, dict(status="Rejected", outcome="OrderRejected"))
    saved = original if original is not None else receipt(client.post(request))
    record.update(receipt=saved, acknowledgedBeforeRestart=original is not None)
    final = poll(saved["resultUrl"])
    record["completion"] = final
    expect(final, expected, "original completion")
    expect(client.post(request), (202, saved), "identity replay")
    expect(client.post(dict(request, quantity=4)), (409, {"code": "RequestIdentityConflict"}), "conflict")
    stock = 5 if terminal or reject else 2
    rows = [] if terminal or reject else [["a", "stock", 3]]
    status = "Draft" if terminal else "Submitted"
    limit = dict(maxPerOrder=2147483647) if order_limit else {}
    expect(read("/inventory/stock"), (200, dict(sku="stock", available=stock, **limit)), "stock")
    expect(read("/orders/a/details"), (200, dict(id="a", status=status, reservations=[] if not rows else
           [dict(id="a", sku="stock", quantity=3, availableStock=2)])), "details")
    expect(facts(), dict(status=status, available=stock, rows=rows), "recovered ledger")
    if not reject:
        for key, count, outcome in (("b", stock, "ReservedAndSubmitted"), ("c", 1, "InsufficientStock")):
            next_id = receipt(client.post(intent(key, count)))
            expect(poll(next_id["resultUrl"]), (200, dict(status="Submitted" if key == "b" else "Rejected",
                   outcome=outcome)), "follow-up " + key)
        rows.append(["b", "stock", stock])
        stock = 0
    record["physical"] = facts()
    expect(record["physical"], dict(status=status, available=stock, rows=rows), "final ledger")
    expect(read("/inventory/untouched"), (200, dict(sku="untouched", available=9, **limit)), "unrelated stock")
    expect(read("/orders/untouched"), (200, dict(id="untouched", status="Draft")), "unrelated order")


def scenario(host, db, record, *, base=NODE, instrumented=None):
    """Recover a single intent, retrying only a dropped admission, then test another restart."""
    point = record["point"]
    # Timing replays share the host filesystem across fresh schedulers and databases.
    marker = f"/tmp/marker-{point}-{secrets.token_hex(12)}"
    client = Client(host)
    request = intent("a", 3)
    hook = "FAIL" if point == "terminal-failure" else "CRASH"
    boundary = "before-reserve" if hook == "FAIL" else point
    # The hidden host only injects faults. Control and recovery use the production entry point.
    runtime = base
    if point != "none":
        initial = instrumented or base
        runtime = replace(initial, program=(
            "env", f"EVAL_{hook}_POINT={boundary}", f"EVAL_{hook}_MARKER={marker}", *initial.program))
    exercise(record, client, request,
             start=lambda first: serve(host, runtime=runtime if first else base),
             stop=lambda: kill(host),
             observe=lambda: barrier(host, db, point, marker, record, external=instrumented is not None),
             finish=lambda original: verify_completion(client, db, request, original, record),
             read=lambda path: get(host, path), facts=lambda: ledger(db, record.get("dotnet")))


def exercise(record, client, request, *, start, stop, observe, finish, read, facts):
    """Run one schedule. Only an unacknowledged request may be resubmitted before polling."""
    point = record["point"]
    interrupted = point not in ("none", "terminal-failure")
    with start(True):
        # Dispatch may run inline before the handler returns 202, or on a separate worker.
        # Watch the marker concurrently and allow replay only if the connection actually drops.
        if point in ("before-admission-commit", "after-admission-commit", "before-dispatch"):
            with ThreadPoolExecutor() as pool:
                pending = pool.submit(client.post, request)
                try:
                    observe()
                    # Only unscored timing replays allow extra worker progress before the kill.
                    if "delayMs" in record:
                        time.sleep(record["delayMs"] / 1000)
                finally:
                    stop()
                original = protocol.acknowledged_receipt(pending)
        else:
            original = receipt(client.post(request))
            if point != "none":
                observe()
            if interrupted:
                stop()
            else:
                finish(original)
    if interrupted:
        with start(False):
            finish(original)
    with start(False):
        saved = record["receipt"]
        expect(client.post(request), (202, saved), "restart identity")
        expect(read(saved["resultUrl"]), record["completion"], "restart result")
        expect(facts(), record["physical"], "restart ledger")


def capacity(host, record, *, base=NODE):
    """Batch loopback admissions in one process and reuse the independent overflow oracle."""
    client = Client(host)
    with serve(host, runtime=base):
        first = fill(client, record, lambda requests: batch(host, requests))
        kill(host)
    with serve(host, runtime=base):
        at_capacity(client, (202, first), "restart")


def batch(host, requests):
    """Batch Docker curl launches while preserving the raw status and body of each request."""
    args = ["curl"]
    for payload in requests:
        if len(args) > 1:
            args.append("--next")
        args.extend(["-sS", "--max-time", "5", "-w", "\t%{http_code}\n",
                     "-H", "Content-Type: application/json", "-d", json.dumps(payload),
                     "http://127.0.0.1:5088/fulfillment"])
    lines = command(host, *args).stdout.splitlines()
    expect(len(lines), len(requests), "batch size")
    for line in lines:
        body, status = line.rsplit("\t", 1)
        yield int(status), body


def fill(client, record, send):
    """Require identical concurrent duplicate replies and 1,000 distinct retained identities."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        replies = list(pool.map(client.post, [request_for(0)] * 5))
    record["initialStatuses"] = [status for status, _ in replies]
    first = receipt(replies[0])
    expect(replies, [(202, first)] * 5, "concurrent duplicates")
    # Keep assertions outside the container and avoid starting 999 Docker clients.
    identities = {first["operationId"]}
    for start in range(1, CAPACITY, 50):
        requests = [request_for(i) for i in range(start, min(start + 50, CAPACITY))]
        for status, body in send(requests):
            if status != 202:
                record.update(failedAt=len(identities) + 1, responseBody=body[:300])
            saved = receipt((status, json.loads(body) if body else None))
            identities.add(saved["operationId"])
    expect(len(identities), CAPACITY, "distinct identities")
    record.update(distinct=len(identities), concurrentDuplicates=len(replies))
    at_capacity(client, (202, first), "fill")
    return first


def engine_observation(db, scheduler):
    """Sample real scheduler state independently of the participant's own result table."""
    if scheduler:
        raw = subprocess.check_output(["docker", "exec", scheduler, "temporal", "workflow", "list",
                                       "--output", "json"], timeout=15, text=True)
        runs = json.loads(raw) or []
        return dict(engine="Temporal", executions=len(runs),
                    workflows=sorted({entry["type"]["name"] for entry in runs}))
    if scalar(db, "SELECT to_regclass('public.cluster_messages') IS NOT NULL") != "t":
        return dict(engine="Effect Cluster", messages=None)
    messages = scalar(db, """SELECT coalesce(json_agg(s),'[]') FROM (
        SELECT entity_type,tag,count(*) FROM cluster_messages
        GROUP BY entity_type,tag ORDER BY entity_type,tag) s""")
    return dict(engine="Effect Cluster", messages=json.loads(messages))


def grade(work, image, *, tests=False, temporal_image=None, native=False):
    """Run each schedule on a fresh restore and separate candidate failures from harness errors."""
    if tests:
        # Native suites launch multiple real workers. Bound the suite separately
        # from the protocol deadline for recovery of one acknowledged request.
        return release_grade(work, image, tests=True, temporal_image=temporal_image,
                             test_timeout=300 if native else 120)
    records = []
    env = dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    if temporal_image:
        env["TEMPORAL_ADDRESS"] = "127.0.0.1:7233"
    with compiled_host(work, image=image, runtime=NODE, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        for point in [*protocol.POINTS, "capacity"]:
            record = dict(point=point)
            with (carried_database(host, *seed_for("conventional")) as db,
                  temporal_service(host, temporal_image) as scheduler):
                status = "Submitted" if point == "after-release" else "Draft"
                sql(db, f"""INSERT INTO orders(id,status) VALUES
                    ('a','{status}'),('b','Draft'),('c','Draft'),('untouched','Draft');
                    INSERT INTO inventory(sku,available) VALUES ('stock',5),('untouched',9);""")
                for _ in range(2):
                    migrated = command(host, *NODE.program, "--migrate", check=False)
                    if migrated.returncode:
                        return dict(kind="migration", point=point, cases=records,
                                    detail=(migrated.stdout + migrated.stderr)[-2400:])
                try:
                    if point == "capacity":
                        capacity(host, record)
                    else:
                        scenario(host, db, record)
                    record["kind"] = "passed"
                except AssertionError as error:
                    record.update(kind="behavior", detail=str(error))
                except RuntimeError as error:
                    if not str(error).startswith("Host readiness failed"):
                        raise
                    return dict(kind="startup", point=point, cases=records, detail=str(error))
                if native and point not in ("capacity", "terminal-failure"):
                    try:
                        record["scheduler"] = engine_observation(db, scheduler)
                    except (ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
                        record["observationError"] = str(error)[:300]
            records.append(record)
            print(point, record["kind"], record.get("detail", ""), flush=True)
    return dict(kind="passed" if all(r["kind"] == "passed" for r in records) else "behavior", cases=records)


def successive(host, db):
    """Interrupt two orders on one store and separately time marker arrival and result recovery."""
    import time

    client = Client(host)
    sql(db, """INSERT INTO orders(id,status) VALUES ('a','Draft'),('b','Draft');
        INSERT INTO inventory(sku,available) VALUES ('stock',5);""")
    evidence = []
    rows = []
    for key, quantity, point in (("a", 3, "after-reserve"), ("b", 2, "after-submit")):
        marker = "/tmp/series-" + point
        runtime = replace(NODE, program=("env", f"EVAL_CRASH_POINT={point}", f"EVAL_CRASH_MARKER={marker}",
                                         *NODE.program))
        with serve(host, runtime=runtime):
            saved = receipt(client.post(intent(key, quantity)))
            started = time.monotonic()
            protocol.wait_until(lambda: command(host, "test", "-f", marker, check=False).returncode == 0, 90, point)
            marker_seconds = round(time.monotonic() - started, 3)
            before = ledger(db)
            expect(before, dict(status="Draft" if key == "a" else "Submitted",
                                available=2 if key == "a" else 0, rows=rows), "series barrier")
            expect(get(host, "/orders/" + key), (200, dict(id=key, status="Draft" if key == "a" else "Submitted")),
                   "interrupted order")
            kill(host)
        with serve(host, runtime=NODE):
            started = time.monotonic()
            final = result(host, saved["resultUrl"])
            seconds = round(time.monotonic() - started, 3)
            expect(final, (200, dict(status="Submitted", outcome="ReservedAndSubmitted")), "series recovery")
            rows.append([key, "stock", quantity])
            after = ledger(db)
            expect(after, dict(status="Submitted", available=2 if key == "a" else 0, rows=rows), "series ledger")
            for prior in evidence:
                expect(get(host, prior["receipt"]["resultUrl"]), final, "retained earlier result")
            evidence.append(dict(point=point, receipt=saved, markerSeconds=marker_seconds,
                                 recoverySeconds=seconds, before=before, after=after, result=final))
            kill(host)
    return dict(cases=evidence)
