"""Compare the real HTTP and MCP offers with independent bounds and the actual lifecycle command handlers."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys

from dispatch_oracle import offer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "remainder"))
from grade import DLL, WrongObservation, carried_database, compiled_host, get, http, serve
from rollback import sql, scalar


def equal(label, expected, actual):
    """Report an observable behavioral difference at its first failing obligation."""
    if expected != actual:
        raise WrongObservation(label, expected, actual)


def mcp(host, order):
    """Initialize the real stdio server and issue a call with the independently built official client."""
    binary = HERE / "client/bin/Debug/net10.0/Client.dll"
    if not binary.exists():
        raise RuntimeError("Build the grader MCP client before evaluating a submission")
    call = subprocess.run(["dotnet", str(binary), host, DLL, order], capture_output=True, text=True, timeout=20)
    if call.returncode:
        raise WrongObservation("product-mcp-call", "successful MCP exchange", call.stderr[-1400:])
    return json.loads(call.stdout)


def exercise(host, db, arm):
    """Probe both transports, stale offers, state preservation, boundaries and restart on the carried warehouse."""
    table, key = ("orders", "id") if arm == "conventional" else ("cohesive_orders", "order_id")
    where = f" WHERE {key}='legacy'" + ("" if arm == "conventional" else " AND partition_key='local'")
    fence = "" if arm == "conventional" else ", observation_version=observation_version+1"
    def seed(state):
        """Install one independently generated committed writer state in the disposable legacy row."""
        status, held, remaining, released = state
        sql(db, f"UPDATE {table} SET status='{status}', shipping_hold={held},remaining={remaining},"
                f"released={released}{fence}{where}")

    def check(order, state, both=True):
        """Check exact offers and ensure discovery leaves the stored order tuple untouched."""
        expected = offer(order, *state)
        before = scalar(db, f"SELECT xmin FROM {table}" + where)
        equal("http-actions", (200, expected), get(host, f"/orders/{order}/actions"))
        if both:
            equal("mcp-actions", dict(error=False, body=expected), mcp(host, order))
        equal("read-only", before, scalar(db, f"SELECT xmin FROM {table}" + where))

    rng = random.Random(132)
    with serve(host):
        check("legacy", ("Packed", True, 2, 1))
        check("control", ("Packed", False, 4, 0))
        equal("unknown-http", 404, get(host, "/orders/missing/actions")[0])
        equal("unknown-mcp", True, mcp(host, "missing")["error"])
        equal("reset-hold", 200, http(host, "hold")[0])
        equal("stale-ship-rejected", 409, http(host, "ship", 1)[0])
        states = [("Packed", True, 4, 2), ("Packed", True, 4, 0), ("Packed", False, 4, 0),
                  ("Submitted", False, 4, 0), ("Draft", False, 4, 0), ("Shipped", False, 0, 0),
                  ("Cancelled", False, 3, 0)]
        for _ in range(18):
            n = rng.randint(1, 20)
            states.append(("Packed", True, n, rng.randint(0, n)))
        probes = 0
        for index, state in enumerate(states):
            seed(state)
            check("legacy", state, both=index < 7)
            candidates = {a["name"]: a for a in offer("legacy", *state)["actions"]}
            for name in ["pack", "unpack", "hold", "release", "submit", "cancel", "ship", "release-quantity"]:
                if index >= 7 and name not in ("ship", "release-quantity"):
                    continue
                maximum = candidates.get(name, {}).get("maxQuantity", 0)
                values = sorted({0, 1, maximum, maximum+1}) if name in ("ship", "release-quantity") else [None]
                for n in values:
                    seed(state)
                    accepted = name in candidates and (n is None or 1 <= n <= maximum)
                    equal("invocation-"+name, accepted, http(host, name, n)[0] == 200)
                    probes += 1
        seed(("Packed", True, 2, 1))
    with serve(host):
        check("legacy", ("Packed", True, 2, 1))
        equal("retained-view", (200, dict(orderId="legacy", quantity=1)), get(host, "/orders/legacy/shippable"))
    return dict(kind="passed", writerStates=len(states), commandProbes=probes, seed=132)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("arm")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    facts = json.loads((args.archive / "checkpoint.json").read_text())
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve(), environment={"Shippable__PositionKey": facts["fixturePositionKey"]}) as (host, build):
                if build.returncode:
                    result = dict(kind="build", detail=(build.stdout + build.stderr)[-2000:])
                else:
                    with carried_database(host, args.archive/"database.dump", facts["databaseSha256"], logical=True) as db:
                        result = exercise(host, db, args.arm)
    except WrongObservation as error:
        result = error.result
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
