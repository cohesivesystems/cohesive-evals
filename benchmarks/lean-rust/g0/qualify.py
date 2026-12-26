"""Offline development qualification of the external G0 starter and its host-local receipts."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import time

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.http_client import HttpClient
from cohesive_evals.postgres import verification_run
from cohesive_evals.qualification import failure
from cohesive_evals.runtime import host, wait
from stage import IMAGE, PUBLIC, SDK, SOLVER, inventory

SUITE = PUBLIC / "tests/contract_tests.py"
# Run before application code in the same unprivileged, disconnected container.
PROBE = r"""
test "$(id -u)" = 65534
test "$(wc -l < /proc/net/route)" -eq 1
test -z "$(grep -v " lo$" /proc/net/if_inet6)"
test ! -e /var/run/docker.sock
test ! -e /sdk/.git
test ! -e /starter/.git
test ! -e /sdk/Examples
test ! -e /workspace
test ! -e /grader
test ! -e /root/.ssh
test ! -e /tmp/.aws
test ! -e /sdk/Tests
test -z "$(find /sdk -name '*.lean')"
test -z "$(find / -xdev -path /opt/lean -prune -o \
    \( -name '*.lean' -o -name .git -o -name contract_tests.py -o -name cohesive_evals \) -print 2>/dev/null)"
test -z "$(find /starter -type l)"
test -z "$(env | grep -Ev '^(PATH|HOME|LEAN_NUM_THREADS|PWD)=' || true)"
if touch /sdk/write-test || touch /starter/write-test; then exit 1; fi
echo "Offline, read-only package and starter checks passed" >&2
mkdir app
cp -R /starter/. app/
cd app
sh build.sh
"""


class Behavior(Exception):
    """Name a failed contract observation separately from a failed setup."""

    def __init__(self, label, actual):
        """Record the affected check and exact unexpected observation."""
        self.assertion = label
        super().__init__(f"{label}: {actual!r}")


def check(label, actual, expected):
    """Fail a named behavioral check on any unequal result."""
    if actual != expected:
        raise Behavior(label, actual)


def verify(package, digest):
    """Require a separately pinned manifest and reject additions or changes before mounting."""
    manifest = package / "pin.json"
    if sha(manifest) != digest:
        raise ValueError("Package manifest mismatch")
    pin = read_json(manifest)
    if pin["revision"] != SDK or pin["toolchain"] != IMAGE:
        raise ValueError("Unexpected SDK or toolchain")
    runtime = package / "cohesive-runtime"
    if runtime.is_symlink() or sha(runtime) != pin["runtime"]:
        raise ValueError("Unexpected runtime")
    if inventory(package / "app") != pin["application"]:
        raise ValueError("Unexpected starter contents")
    modules = inventory(package / "sdk")
    if modules != pin["modules"] or not SOLVER.items() <= modules.items():
        raise ValueError("Unexpected SDK contents")


def build(package, app, out):
    """Compile an isolated copy and frame the exact exported bytes for the Rust host."""
    out.mkdir()
    command = [
        "docker", "run", "--rm", "--pull=never", "--network", "none",
        "--cpus", "2", "--memory", "6g", "--pids-limit", "256",
        "--read-only", "--tmpfs", "/tmp:rw,mode=1777,size=1024m",
        "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "-v", f"{package}/sdk:/sdk:ro", "-v", f"{app}:/starter:ro",
        "-w", "/tmp", "--entrypoint", "/usr/bin/env", IMAGE,
        "-i", "HOME=/tmp", "LEAN_NUM_THREADS=2", "PATH=/opt/lean/bin:/usr/bin:/bin",
        "/bin/sh", "-ec", PROBE,
    ]
    with (out / "build.log").open("wb") as log:
        raw = subprocess.check_output(command, stderr=log, timeout=180).strip()
    json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest().encode()
    artifact = out / "service.cohesive"
    artifact.write_bytes(b'{"sha256":"' + digest + b'","model":' + raw + b'}')
    return artifact


def visible(argument):
    """Use the unchanged visible suite outside the participant and classify assertion failures."""
    result = subprocess.run(
        [sys.executable, "-B", SUITE, argument], capture_output=True, text=True,
        env={"PYTHONPATH": str(PUBLIC.parents[3])}, timeout=180)
    if result.returncode:
        if argument != "--seed" and "AssertionError" in result.stderr:
            raise Behavior("visible G0", result.stderr)
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


@contextmanager
def serve(db, runtime, artifact, database, seed=None):
    """Optionally import offline, then wait for a fresh ephemeral listening address."""
    out = artifact.parent
    env = {
        "COHESIVE_ADDR": "127.0.0.1:0",
        "COHESIVE_RESOURCE_primary":
            f"postgres://postgres:fixture-only@127.0.0.1:{db.port}/{database}?sslmode=disable",
    }
    if seed is not None:
        subprocess.run([runtime, "seed", artifact, seed], env=dict(env, COHESIVE_SETUP="1"),
                       check=True, timeout=180)
    log = out / "host.log"
    offset = log.stat().st_size if log.exists() else 0

    def address():
        """Ignore the listening address from a previous process on restart."""
        match = re.search(rb"listening (http://127[.]0[.]0[.]1:[0-9]+)\n", log.read_bytes()[offset:])
        return match.group(1).decode() if match else None

    with host([runtime, "serve", artifact], out, out, env) as process:
        yield HttpClient(wait(process, address, "Rust HTTP host"))


@contextmanager
def blocked(db):
    """Hold the entity table until an actual pending poll and duplicate are observed."""
    command = ["docker", "exec", "-i", db.container, "psql", "-XqAt",
               "-v", "ON_ERROR_STOP=1", "-U", "postgres"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as sql:
        try:
            sql.stdin.write("BEGIN; LOCK TABLE cohesive.entities IN ACCESS EXCLUSIVE MODE; SELECT 1;\n")
            sql.stdin.flush()
            if not select.select([sql.stdout], [], [], 10)[0] or sql.stdout.readline() != "1\n":
                raise RuntimeError("Could not lock entity table")
            yield
        finally:
            # Closing stdin also releases the lock if an assertion interrupts this probe.
            sql.communicate("ROLLBACK;\n", timeout=10)


def poll(client, path):
    """Return the first terminal observation or fail the bounded polling contract."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        result = client.request("GET", path)
        if result[0] != 202:
            return result
        time.sleep(0.02)
    raise Behavior("poll deadline", path)


REQUEST = dict(requestId="held", orderId="unrelated", sku="unrelated-sku", quantity=1)


def pending(db, client):
    """Exercise idempotency and conflict before execution can touch storage."""
    with blocked(db):
        status, receipt = client.request("POST", "/fulfillment", REQUEST)
        check("admission", status, 202)
        path = receipt["resultUrl"]
        check("pending", client.request("GET", path)[0], 202)
        check("pending duplicate", client.request("POST", "/fulfillment", REQUEST), (202, receipt))
        check("pending conflict", client.request("POST", "/fulfillment", dict(REQUEST, quantity=2)),
              (409, {"code": "RequestIdentityConflict"}))
    check("completion", poll(client, path),
          (200, {"status": "Submitted", "outcome": "ReservedAndSubmitted"}))
    return path


def edited_checks(db, client):
    """Verify the edited route, a forced execution failure and full lifetime admission limit."""
    # Same failure point used by the SDK's fulfillment smoke test. Only this disposable
    # database is affected. Subsequent OrderMissing requests never record a reservation.
    subprocess.run(["docker", "exec", db.container, "psql", "-U", "postgres", "-d", "edited",
                    "-v", "ON_ERROR_STOP=1", "-c",
                    "ALTER TABLE cohesive.receipts ADD CHECK (operation <> 'fulfillment/record') NOT VALID"],
                   check=True, timeout=10)
    status, receipt = client.request("POST", "/fulfillment", REQUEST)
    check("edited admission", status, 202)
    path = receipt["resultUrl"]
    check("edited route", path, "/receipts/" + receipt["operationId"])
    check("old route", client.request("GET", "/fulfillment/results/" + receipt["operationId"])[0], 404)
    failed = (500, {"code": "ExecutionFailed"})
    check("execution failure", poll(client, path), failed)
    ids = {receipt["operationId"]}
    for i in range(1, 1000):
        request = dict(REQUEST, requestId=f"capacity-{i}", orderId="absent")
        status, last = client.request("POST", "/fulfillment", request)
        check(f"capacity {i + 1}", status, 202)
        ids.add(last["operationId"])
    check("distinct operations", len(ids), 1000)
    check("queue drained", poll(client, last["resultUrl"]),
          (200, {"status": "Rejected", "outcome": "OrderMissing"}))
    check("full", client.request("POST", "/fulfillment", dict(REQUEST, requestId="overflow"))[0], 503)
    check("full replay", client.request("POST", "/fulfillment", REQUEST), (202, receipt))
    check("stable failure", client.request("GET", path), failed)


def qualify(package, digest, output):
    """Compile both applications before starting a single private PostgreSQL container."""
    verify(package, digest)
    starter = package / "app"
    app = output / "app"
    shutil.copytree(starter, app)
    source = app / "G0/Benchmark.lean"
    source.write_text(source.read_text().replace('pollPath := "/fulfillment/results/{id}"',
                                                 'pollPath := "/receipts/{id}"'))
    original = build(package, starter, output / "original")
    edited = build(package, app, output / "edited")
    verify(package, digest)
    if sha(original) == sha(edited):
        raise RuntimeError("External edit did not change deployment")
    runtime = package / "cohesive-runtime"
    seed = output / "seed.json"
    dump(seed, visible("--seed"))
    with verification_run(output / "live", "g0-lean", Behavior, container_args=("--pull=never",)) as db:
        db.condition = "public G0"
        with serve(db, runtime, original, "postgres", seed) as client:
            check("no online seed", client.request("POST", "/seed", {})[0], 404)
            observations = visible(client.url)
            dump(output / "visible.json", observations)
            db.condition = "pending"
            path = pending(db, client)
        db.condition = "host restart"
        with serve(db, runtime, original, "postgres") as client:
            check("lost local receipt", client.request("GET", path)[0], 404)
            check("stored effect", client.request("GET", "/inventory/unrelated-sku"),
                  (200, {"sku": "unrelated-sku", "available": 4}))
        db.condition = "external edit"
        subprocess.run(["docker", "exec", db.container, "createdb", "-U", "postgres", "edited"],
                       timeout=10, check=True)
        with serve(db, runtime, edited, "edited", seed) as client:
            edited_checks(db, client)
        db.report(dict(sdk=SDK, manifest=digest, publicSuite=sha(SUITE), seed=sha(seed),
                       visible=len(observations), original=sha(original), edited=sha(edited),
                       pending=[202, 200], pendingConflict=409, afterRestart=404, available=4,
                       admissionLimit=1000, overflow=503, replayAtLimit=202, failure=500))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("digest")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir()
    try:
        qualify(args.package.resolve(), args.digest, output)
    except Exception as error:
        # The live fixture writes its own named failure record once it takes ownership.
        if not (output / "live/failure.json").exists():
            dump(output / "failure.json", failure(error))
        raise
