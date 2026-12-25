"""Build a frozen submission and grade public commands against the independent partial-release oracle."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.runtimes import dotnet
from author_database import CONNECTION, carried_database, seed_for
from cohesive_evals.harness.sandbox import SDK, command, compiled_host as isolated_build
from cohesive_evals.oracles.release import Order
from cohesive_evals.oracles.protocol import transition

PROJECT = "src/Fulfillment.Application"
DLL = f"{PROJECT}/bin/Debug/net10.0/Fulfillment.Application.dll"


DOTNET = dotnet(PROJECT, DLL, "http://127.0.0.1:5088")


@contextmanager
def serve(name, *, runtime=DOTNET, port=5088, site=None, dll=DLL):
    """Start the frozen binary and wait for HTTP readiness, preserving setup errors separately."""
    prefix = "/tmp/web" if port == 5088 else f"/tmp/web-{int(port)}"
    args = [*runtime.program, *runtime.listen]
    if port != 5088 or site is not None or dll != DLL:
        if runtime != DOTNET:
            raise ValueError("Partner sites, replacement assemblies and custom ports require the .NET host")
        args = ["dotnet", dll, "--urls", f"http://127.0.0.1:{int(port)}"]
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
        # A worker may catch TERM and keep polling. A teardown timeout would
        # otherwise replace the case outcome (including assertion failures).
        command(name, "sh", "-c", """
            pid=$(cat "$1.pid") || exit 1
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
        """, "server", prefix, timeout=15)


def http(name, operation="shipping", quantity=None, key="legacy"):
    """Return the actual status and decoded body from an order endpoint inside this network."""
    args = ["curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}"]
    if operation != "shipping":
        args += ["-X", "POST"]
    if quantity is not None:
        args += ["-H", "Content-Type: application/json", "-d", json.dumps(dict(quantity=quantity))]
    body, status = command(name, *args, f"http://127.0.0.1:5088/orders/{key}/{operation}").stdout.rsplit("\n", 1)
    return int(status), json.loads(body) if body else None


def exercise(name, migrate, *, runtime=DOTNET, oracle=None, serve=serve, http=http):
    """Compare each command response and persisted read, and restart midway through the release example."""
    @contextmanager
    def open_host():
        """Rerun migration before each host launch and bind its transport."""
        if migrate:
            command(name, *runtime.program, *migrate)
        with serve(name, runtime=runtime):
            yield partial(http, name)

    return exercise_host(open_host, oracle=oracle)


def exercise_host(open_host, *, oracle=None):
    """Grade either host using the same public responses and selected transition oracle."""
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
                expected, actual = transition("partial-release", actual, op, qty, executable=oracle)
                status, body = request(op, qty)
                label = f"{i}.{index}.{op}"
                equal(label + ".status", status, expected)
                if expected == 200 and op not in ("pack", "unpack"):
                    equal(label + ".body", body, view())
                equal(label + ".persisted", request(), (200, view()))
            equal(f"missing-{i}", request("release-quantity", 1, "missing")[0], 404)
    return dict(kind="behavioral" if failures else "passed", passed=checks, failures=failures)


def compiled_host(work, *, environment=None, image=SDK, runtime=DOTNET):
    """Bind the fulfillment database only for graders that use this application."""
    env = {"ConnectionStrings__Orders": CONNECTION, **(environment or {})}
    return isolated_build(work, runtime=runtime, environment=env, image=image)


def grade(work, arm, migrate, *, oracle=None):
    """Restore the original archive, apply the supplied migration and grade a compiled candidate."""
    with compiled_host(work) as (name, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        with carried_database(name, *seed_for(arm)):
            return exercise(name, migrate, oracle=oracle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm")
    parser.add_argument("output", type=Path)
    parser.add_argument("--migration-arg", action="append")
    parser.add_argument("--oracle", nargs=argparse.REMAINDER,
                        help="Trusted oracle executable and arguments (last option). Defaults to in-process Python.")
    args = parser.parse_args()
    try:
        result = grade(args.work.resolve(), args.arm, args.migration_arg, oracle=args.oracle)
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
