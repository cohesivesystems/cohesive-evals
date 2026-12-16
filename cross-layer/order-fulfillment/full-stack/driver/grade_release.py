"""Build a frozen submission and grade public commands against the independent partial-release oracle."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
from functools import partial
import json
from pathlib import Path
import secrets
import subprocess
import time

from author_database import CONNECTION, carried_database, seed_for
from participant import SDK
from release_oracle import Order, step

PROJECT = "src/Fulfillment.Application"
DLL = f"{PROJECT}/bin/Debug/net10.0/Fulfillment.Application.dll"


def command(name, *args, check=True):
    """Run a bounded command in the candidate container and retain output for classification."""
    return subprocess.run(["docker", "exec", "-w", "/tmp/work", name, *args], text=True,
                          capture_output=True, check=check, timeout=120)


@contextmanager
def serve(name, *, port=5088, site=None):
    """Start the frozen binary and wait for HTTP readiness, preserving setup errors separately."""
    prefix = "/tmp/web" if port == 5088 else f"/tmp/web-{int(port)}"
    args = ["dotnet", DLL, "--urls", f"http://127.0.0.1:{int(port)}"]
    if site is not None:
        args.extend(["--PartnerSite", site])
    command(name, "sh", "-ec", 'prefix=$1; shift; "$@" >"$prefix.log" 2>&1 & echo $! >"$prefix.pid"',
            "server", prefix, *args)
    try:
        for _ in range(80):
            if command(name, "curl", "-sS", "-o", "/dev/null", f"http://127.0.0.1:{port}/orders/legacy/shipping",
                       check=False).returncode == 0:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Host readiness failed: " + command(name, "cat", prefix + ".log").stdout[-1200:])
        yield
    finally:
        command(name, "sh", "-c", f'kill "$(cat {prefix}.pid)" && while kill -0 "$(cat {prefix}.pid)" 2>/dev/null; do test -d /proc/$(cat {prefix}.pid) || break; grep -q "State:.*Z" /proc/$(cat {prefix}.pid)/status && break; sleep 0.1; done', check=False)


def http(name, operation="shipping", quantity=None, key="legacy"):
    """Return the actual status and decoded body from an order endpoint inside this network."""
    args = ["curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}"]
    if operation != "shipping":
        args += ["-X", "POST"]
    if quantity is not None:
        args += ["-H", "Content-Type: application/json", "-d", json.dumps(dict(quantity=quantity))]
    body, status = command(name, *args, f"http://127.0.0.1:5088/orders/{key}/{operation}").stdout.rsplit("\n", 1)
    return int(status), json.loads(body) if body else None


def exercise(name, migrate):
    """Compare each command response and persisted read, and restart midway through the release example."""
    @contextmanager
    def open_host():
        """Apply the participant migration on every launch and bind its HTTP transport."""
        if migrate:
            command(name, "dotnet", DLL, *migrate)
        with serve(name):
            yield partial(http, name)

    return exercise_host(open_host)


def exercise_host(open_host):
    """Drive the same carried-order scenario through any restarting HTTP fixture."""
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
        with open_host() as request:
            equal(f"open-{i}", request(), (200, view()))
            for index, (op, qty) in enumerate(sequence):
                expected, actual = step(actual, op, qty)
                status, body = request(op, qty)
                label = f"{i}.{index}.{op}"
                equal(label + ".status", status, expected)
                if expected == 200 and op not in ("pack", "unpack"):
                    equal(label + ".body", body, view())
                equal(label + ".persisted", request(), (200, view()))
            equal(f"missing-{i}", request("release-quantity", 1, "missing")[0], 404)
    return dict(kind="behavioral" if failures else "passed", passed=checks, failures=failures)


@contextmanager
def compiled_host(work, *, environment=None, image=SDK):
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
        build = command(name, "dotnet", "build", PROJECT, "-m:1", "-p:RestoreLockedMode=true", check=False)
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
