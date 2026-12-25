"""Observe the existing Node hosts after a kill between submission and reservation creation."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

CASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CASE / "tasks/driver"))
sys.path.insert(0, str(CASE / "tasks/remainder"))
from author_typescript import ARMS, NODE, POSTGRES_ENV, prepare, record, sha
from author_session import temporal_service
from author_database import carried_database, seed_for
from grade_release import command, compiled_host, serve
from grade import get
from rollback import sql, scalar


def facts(db, key):
    """Read the independently observed stock and order ledger in a single statement."""
    return json.loads(scalar(db, f"""
        SELECT json_build_object('status',status,'available',available,
          'reservations',(SELECT count(*) FROM reservations WHERE order_id='{key}'))
        FROM orders CROSS JOIN inventory WHERE orders.id='{key}' AND inventory.sku='{key}'
    """))


def admit(host, key):
    """Submit a known one-line order and require an acknowledged result URL."""
    payload = dict(requestId=key, orderId=key, sku=key, quantity=3)
    raw = command(host, "curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}", "-H",
                  "Content-Type: application/json", "-d", json.dumps(payload),
                  "http://127.0.0.1:5088/fulfillment").stdout
    body, status = raw.rsplit("\n", 1)
    receipt = json.loads(body)
    if status != "202" or receipt["resultUrl"] != "/fulfillment/results/" + receipt["operationId"]:
        raise ValueError("Expected a 202 receipt")
    return receipt


def result(host, url):
    """Poll a pending result for up to the protocol deadline, never resubmitting."""
    return poll(lambda path: get(host, path), url)


def poll(read, url):
    """Use the matched deadline for both Docker and direct loopback transports."""
    deadline = time.monotonic() + 120
    while True:
        response = read(url)
        if response[0] != 202 or time.monotonic() >= deadline:
            return response
        time.sleep(.1)


def probe(host, db):
    """Run a successful control and interrupt a separate request at a verified database barrier."""
    sql(db, """INSERT INTO orders(id,status) VALUES ('control','Draft'),('interrupt','Draft');
        INSERT INTO inventory(sku,available) VALUES ('control',5),('interrupt',5);""")
    with serve(host, runtime=NODE):
        control = admit(host, "control")
        completed = result(host, control["resultUrl"])
        if completed != (200, dict(status="Submitted", outcome="ReservedAndSubmitted")) or facts(db, "control") != dict(
                status="Submitted", available=2, reservations=1):
            raise ValueError("No-crash control failed")
        # SHARE permits the initial read but blocks INSERT after the two earlier step commits.
        with subprocess.Popen(["docker", "exec", "-i", db, "psql", "-XqAt", "-U", "postgres", "-d", "orders",
                               "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as lock:
            lock.stdin.write("BEGIN; LOCK TABLE reservations IN SHARE MODE; SELECT 'ready';\n")
            lock.stdin.flush()
            if lock.stdout.readline().strip() != "ready":
                raise RuntimeError("Could not establish reservation barrier")
            receipt = admit(host, "interrupt")
            deadline = time.monotonic() + 10
            while scalar(db, """SELECT count(*) FROM pg_locks WHERE relation='reservations'::regclass
                            AND mode='RowExclusiveLock' AND NOT granted""") != "1":
                if time.monotonic() >= deadline:
                    raise RuntimeError("No blocked reservation insert")
                time.sleep(.05)
            before = facts(db, "interrupt")
            if before != dict(status="Submitted", available=2, reservations=0):
                raise ValueError(f"Unexpected barrier state {before}")
            command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
            lock.communicate("ROLLBACK;\n", timeout=10)
    with serve(host, runtime=NODE):
        resumed = result(host, receipt["resultUrl"])
        retained = result(host, control["resultUrl"])
        after = facts(db, "interrupt")
    return dict(control=completed, controlAfterRestart=retained, acknowledged=receipt,
                beforeKill=before, originalResult=resumed, afterRestart=after)


def main():
    """Keep failed setup distinct from observed behavior in this development control."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--native", type=Path, help="Replay a native scheduler campaign")
    parser.add_argument("--successive", action="store_true", help="Interrupt two orders on a shared database")
    parser.add_argument("--arm", choices=ARMS, help="Probe just one condition")
    parser.add_argument("--temporal-image", help="Pinned Temporal service for a native conventional run")
    sources.add_argument("--submissions", type=Path, help="Replay archived G0 submissions instead of starting hosts")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    for arm in ([args.arm] if args.arm else ARMS):
        scheduler = args.temporal_image if arm == "conventional-typescript" and args.native else None
        if args.native and arm == "conventional-typescript" and not scheduler:
            parser.error("Native conventional replay requires --temporal-image")
        env = dict(POSTGRES_ENV)
        if scheduler:
            env["TEMPORAL_ADDRESS"] = "127.0.0.1:7233"
        with tempfile.TemporaryDirectory() as tmp:
            packages = args.native / arm if args.native else None
            roots, image = prepare(arm, Path(tmp) / "stage", packages=packages)
            metadata = {}
            if args.submissions or args.native:
                submission = packages / "run" if packages else args.submissions / arm
                metadata["patchSha256"] = sha(submission / "submission.patch")
                from continue_typescript import restore_patch
                restore_patch(roots / arm, submission.resolve())
            with compiled_host(roots / arm, runtime=NODE, image=image, environment=env) as (host, build):
                build.check_returncode()
                with carried_database(host, *seed_for("conventional")) as db, temporal_service(host, scheduler):
                    if args.submissions or args.native:
                        command(host, *NODE.program, "--migrate")
                    if args.successive:
                        from recovery import successive
                        observation = successive(host, db)
                    else:
                        observation = probe(host, db)
                record(output / f"{arm}.json", dict(image=image, arm=arm, **metadata, **observation))
                print(arm, observation, flush=True)


if __name__ == "__main__":
    main()
