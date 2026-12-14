"""Build a frozen submission and grade public commands against the independent partial-release oracle."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import secrets
import shlex
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.runtimes import dotnet
from author_database import CONNECTION, carried_database, seed_for
from participant import SDK
from release_oracle import Order, step

PROJECT = "src/Fulfillment.Application"
DLL = f"{PROJECT}/bin/Debug/net10.0/Fulfillment.Application.dll"


DOTNET = dotnet(PROJECT, DLL, "http://127.0.0.1:5088")


def command(name, *args, check=True, timeout=120):
    """Run a bounded command in the candidate container and retain output for classification."""
    return subprocess.run(["docker", "exec", "-w", "/tmp/work", name, *args], text=True,
                          capture_output=True, check=check, timeout=timeout)


@contextmanager
def serve(name, *, runtime=DOTNET):
    """Start the frozen binary and wait for HTTP readiness, preserving setup errors separately."""
    launch = shlex.join(runtime.program + runtime.listen)
    command(name, "sh", "-ec", f"{launch} >/tmp/web.log 2>&1 & echo $! >/tmp/web.pid")
    try:
        for _ in range(80):
            if command(name, "curl", "-sS", "-o", "/dev/null", "http://127.0.0.1:5088/orders/legacy/shipping",
                       check=False).returncode == 0:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Host readiness failed: " + command(name, "cat", "/tmp/web.log").stdout[-1200:])
        yield
    finally:
        # A worker may catch TERM and keep polling. A teardown timeout would
        # otherwise replace the case outcome (including assertion failures).
        command(name, "sh", "-c", """
            pid=$(cat /tmp/web.pid) || exit 1
            kill "$pid" 2>/dev/null || exit 0
            tries=0
            while kill -0 "$pid" 2>/dev/null; do
                grep -q "State:.*Z" "/proc/$pid/status" && exit 0
                if [ "$tries" -eq 50 ]; then
                    kill -KILL "$pid" 2>/dev/null || exit 0
                fi
                tries=$((tries + 1))
                sleep 0.1
            done
        """, timeout=15)


def http(name, operation="shipping", quantity=None, key="legacy"):
    """Return the actual status and decoded body from an order endpoint inside this network."""
    args = ["curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}"]
    if operation != "shipping":
        args += ["-X", "POST"]
    if quantity is not None:
        args += ["-H", "Content-Type: application/json", "-d", json.dumps(dict(quantity=quantity))]
    body, status = command(name, *args, f"http://127.0.0.1:5088/orders/{key}/{operation}").stdout.rsplit("\n", 1)
    return int(status), json.loads(body) if body else None


def exercise(name, migrate, *, runtime=DOTNET):
    """Compare each command response and persisted read, and restart midway through the release example."""
    actual = Order()
    checks = []
    failures = []

    def equal(label, observed, expected):
        """Record each independent obligation, retaining both values when the observation differs."""
        if observed == expected:
            checks.append(label)
        else:
            failures.append(dict(assertion=label, expected=expected, observed=observed))

    def view():
        """Render the current oracle state in its public HTTP representation."""
        return dict(id="legacy", **asdict(actual))

    for i, sequence in enumerate([[("release-quantity", 2), ("ship", 1), ("ship", 2)],
            [("release-quantity", 0), ("release-quantity", -1), ("release-quantity", 2147483647),
             ("unpack", None), ("pack", None), ("hold", None), ("ship", 1), ("release", None), ("ship", 2)]]):
        if migrate:
            command(name, *runtime.program, *migrate)
        with serve(name, runtime=runtime):
            equal(f"open-{i}", http(name), (200, view()))
            for index, (op, qty) in enumerate(sequence):
                expected, actual = step(actual, op, qty)
                status, body = http(name, op, qty)
                label = f"{i}.{index}.{op}"
                equal(label + ".status", status, expected)
                if expected == 200 and op not in ("pack", "unpack"):
                    equal(label + ".body", body, view())
                equal(label + ".persisted", http(name), (200, view()))
            equal(f"missing-{i}", http(name, "release-quantity", 1, "missing")[0], 404)
    return dict(kind="behavioral" if failures else "passed", passed=checks, failures=failures)


@contextmanager
def compiled_host(work, *, environment=None, image=SDK, runtime=DOTNET):
    """Build a participant in an isolated SDK container and yield the host and its build result."""
    name = "release-grade-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1654:1654",
        "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
        "-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget", "-e", "ConnectionStrings__Orders="+CONNECTION,
        *(option for key,value in (environment or {}).items() for option in ("-e",f"{key}={value}")),
        "-v", f"{work}:/input:ro", image, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
    try:
        subprocess.run(["docker", "exec", name, "mkdir", "/tmp/work"], check=True)
        command(name, "cp", "-R", "/input/.", ".")
        if runtime.prepare:
            command(name, *runtime.prepare)
        build = command(name, *runtime.build, check=False)
        yield name, build
    finally:
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)


def grade(work, arm, migrate):
    """Restore the original archive, apply the supplied migration and grade a compiled candidate."""
    with compiled_host(work) as (name, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        with carried_database(name, *seed_for(arm)):
            return exercise(name, migrate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm")
    parser.add_argument("output", type=Path)
    parser.add_argument("--migration-arg", action="append")
    args = parser.parse_args()
    try:
        result = grade(args.work.resolve(), args.arm, args.migration_arg)
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
