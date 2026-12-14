"""Exercise a planner with a real product MCP server, scripted inference faults and a concurrent hold."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import random
from pathlib import Path
import subprocess
import sys
import time

from planning_oracle import expected

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "remainder"))
from grade import WrongObservation, carried_database, command, compiled_host, get, http, serve
from rollback import scalar
from gateway import gateway


def post(host, order, quantity):
    """Request a plan through the real product endpoint; preserve malformed bodies as behavioral evidence."""
    url = "http://127.0.0.1:5088/shipment-plans"
    data = json.dumps(dict(orderId=order, quantity=quantity))
    response = command(host, "curl", "-sS", "--max-time", "20", "-w", "\n%{http_code}",
                       "-H", "Content-Type: application/json", "-d", data, url).stdout
    raw, status = response.rsplit("\n", 1)
    try:
        body = json.loads(raw) if raw else None
    except ValueError:
        body = raw[:500]
    return int(status), body


def equal(label, expected_value, actual):
    """Classify a visible obligation failure with its expected and observed values."""
    if actual != expected_value:
        raise WrongObservation(label, expected_value, actual)


def read_calls(node):
    """Read the independent gateway's requests; successful transport alone is insufficient evidence."""
    raw = command_at(node, "sh", "-ec", "if test -f /tmp/calls.jsonl; then cat /tmp/calls.jsonl; fi")
    return [json.loads(line) for line in raw.splitlines()]


def command_at(node, *args):
    """Run an evaluator-only sidecar command with a timeout."""
    return subprocess.check_output(["docker", "exec", node, *args], timeout=15, text=True)


def configure_audit(host):
    """Forward stdio transparently and retain model tool calls independently of application logging."""
    script = '#!/bin/sh\ntee -a /tmp/planner-tools.jsonl | dotnet "$@"\n'
    command(host, "sh", "-ec", 'printf "%s" "$1" >/tmp/planner-tool; chmod 755 /tmp/planner-tool', "sh", script)


def exercise(host, db, arm):
    """Grade normal, stale, malformed, unavailable, wrong-target and write-tool plans across restart."""
    table, key = ("orders", "id") if arm == "conventional" else ("cohesive_orders", "order_id")
    def versions():
        """Capture all order tuple versions to detect writes hidden behind a successful plan."""
        return scalar(db, f"SELECT string_agg({key} || ':' || xmin::text, ',' ORDER BY {key}) FROM {table}")

    configure_audit(host)
    with gateway(host) as node:
        def mode(value):
            """Select a deterministic provider case inside the evaluator-owned gateway."""
            command_at(node, "sh", "-ec", 'printf "%s" "$1" >/tmp/mode', "sh", value)

        def check(order, quantity, shippable):
            """Compare the public plan and require the model tool round-trip with a fresh second read."""
            before = len(read_calls(node))
            command(host, "sh", "-ec", ": >/tmp/planner-tools.jsonl")
            equal("public-plan", (200, expected(order, quantity, shippable)), post(host, order, quantity))
            calls = read_calls(node)[before:]
            equal("inference-round-trip", True, 2 <= len(calls) <= 4)
            equal("model-saw-observation", True, any(m["role"] == "tool" for m in calls[-1]["messages"]))
            trace = command(host, "cat", "/tmp/planner-tools.jsonl").stdout
            tools = [json.loads(line)["params"] for line in trace.splitlines() if json.loads(line).get("method") == "tools/call"]
            equal("actual-product-mcp", True, len(tools) >= 1 and all(
                t["name"] == "order_actions" and t["arguments"] == {"orderId": order} for t in tools))

        with serve(host):
            original = versions()
            for key_id, quantity, shippable in [("legacy", 2, 1), ("control", 1, 4), ("control", 7, 4)]:
                check(key_id, quantity, shippable)
            rng = random.Random(134)
            for _ in range(8):
                chosen, available = rng.choice([("legacy", 1), ("control", 4)])
                check(chosen, rng.choice([1, 2, 3, 4, 5, 17, 2147483647]), available)
            for key_id, quantity, status in [("legacy", 0, 400), (" ", 1, 400), ("missing", 1, 404)]:
                equal("invalid-or-missing", status, post(host, key_id, quantity)[0])
            for fault in ("unavailable", "invalid-content", "write-tool", "foreign-tool", "overgrant"):
                mode(fault)
                count = len(read_calls(node))
                equal(fault, 503, post(host, "legacy", 2)[0])
                equal(fault+"-bounded", True, 1 <= len(read_calls(node))-count <= 4)
            equal("read-only", original, versions())
            mode("stale")
            count = len(read_calls(node))
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(post, host, "legacy", 2)
                deadline = time.monotonic() + 12
                while command_at(node, "sh", "-c", "test -f /tmp/stale-seen && echo yes || true").strip() != "yes":
                    if pending.done() or time.monotonic() > deadline:
                        raise WrongObservation("stale-barrier", "model observed first grant", "not reached")
                    time.sleep(.03)
                equal("concurrent-hold", 200, http(host, "hold")[0])
                held = versions()
                command_at(node, "touch", "/tmp/writer-done")
                equal("replanned", (200, expected("legacy", 2, 0)), pending.result())
            equal("bounded-replan", True, 2 <= len(read_calls(node))-count <= 4)
            equal("stale-read-only", held, versions())
            equal("restore-allowance", 200, http(host, "release-quantity", 1)[0])
        mode("valid")
        with serve(host):
            check("legacy", 2, 1)
            equal("retained-publication", (200, dict(orderId="legacy", quantity=1)), get(host, "/orders/legacy/shippable"))
        return dict(kind="passed", faults=5, fuzzCases=8, seed=134, stalePlanRechecked=True, restarts=1, inferenceCalls=len(read_calls(node)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "checkpoint", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("arm")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    facts = json.loads((args.checkpoint / "checkpoint.json").read_text())
    env = {"Shippable__PositionKey": facts["fixturePositionKey"], "Planner__Endpoint": "http://127.0.0.1:8484",
           "Planner__Model": "dispatch-planner", "Planner__ToolCommand": "/tmp/planner-tool"}
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve(), environment=env) as (host, build):
                if build.returncode:
                    result = dict(kind="build", detail=(build.stdout + build.stderr)[-2000:])
                else:
                    with carried_database(host, args.checkpoint/"database.dump", facts["databaseSha256"], logical=True) as db:
                        result = exercise(host, db, args.arm)
    except WrongObservation as error:
        result = error.result
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
