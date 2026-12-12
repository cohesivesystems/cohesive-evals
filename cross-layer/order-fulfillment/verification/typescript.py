"""Run shared G0 checks and persisted lifecycle paths against the trusted TypeScript baseline."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import tempfile
import sys

import invariants
from verify import ROOT, free_port

sys.path.insert(0, str(ROOT.parents[1]))
from cohesive_evals.errors import AdapterError
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, run, wait

STACK = "conventional-typescript"


class ObservationFailure(AssertionError):
    """Identify the failed suite or lifecycle path without classifying setup as behavior."""

    def __init__(self, assertion, detail):
        """Retain the suite name and reported discrepancy."""
        self.assertion = assertion
        super().__init__(str(detail))


def listening(port):
    """Return whether the loopback HTTP socket accepts connections."""
    with socket.socket() as listener:
        return listener.connect_ex(("127.0.0.1", port)) == 0


def lifecycle(client, paths, oracle):
    """Compare persisted state after every HTTP command with the existing sequence oracle."""
    traces = []
    for index, commands in enumerate(paths):
        key = f"path-{index}"
        trace = []
        for command in commands:
            action, _, quantity = command.partition(":")
            body = {"quantity": int(quantity)} if quantity else None
            code, _ = client.request("POST", f"/orders/{key}/{action.lower()}", body)
            status, order = client.request("GET", f"/orders/{key}/shipping")
            if code not in (200, 400, 409) or status != 200 or order.get("id") != key:
                raise ObservationFailure(f"{key}/{command}", (code, status, order))
            # Each path needs its own row. Normalize only after verifying the returned identity.
            trace.append(dict(Accepted=code == 200, Id="order-A", Status=order.get("status"),
                              Hold=order.get("held"), Remaining=order.get("remaining")))
        traces.append(trace)
    failures = oracle["trace_differences"](paths, traces)
    if failures:
        raise ObservationFailure("lifecycle", failures[0])
    return dict(paths=len(paths), steps=sum(map(len, traces)))


def packing_routes(client, packing):
    """Check each independent table cell and the post-command status of its seeded order."""
    checks = []
    for state, actions in packing["TABLE"].items():
        for action in actions:
            key = f"packed-{state}-{action}"
            expected, status = packing["decision"](key, state, action)
            observed = client.request("POST", f"/orders/{key}/{action}")
            persisted = client.request("GET", f"/orders/{key}")
            if observed != expected or persisted != (200, {"id": key, "status": status}):
                raise ObservationFailure(key, (observed, persisted, expected, status))
            checks.append(key)
    for action in packing["TABLE"]["Draft"]:
        observed = client.request_bytes("POST", f"/orders/missing/{action}")
        if observed != (404, b""):
            raise ObservationFailure(f"missing-{action}", observed)
        checks.append(f"missing-{action}")
    return checks


def verify(output):
    """Seed a disposable PostgreSQL database and record independent checks on a local build."""
    suite = runpy.run_path(str(ROOT / "conditions/conventional/tests/contract_tests.py"))
    oracle = runpy.run_path(str(ROOT / "lifecycle-sequences/grade.py"))
    sys.path.insert(0, str(ROOT / "evolution"))
    packing = runpy.run_path(str(ROOT / "evolution/packed/packing_checks.py"))
    paths = oracle["coverage"]()
    extra = invariants.fixture()
    seed = {key: values + extra[key] for key, values in suite["SEED"].items()}
    seed["orders"].extend(dict(id=f"path-{i}", status="Submitted", remaining=3) for i in range(len(paths)))
    seed["orders"].extend(packing["fixture"]()["orders"])
    with verification_run(output, "ts-orders", ObservationFailure) as pg, tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / STACK
        shutil.copytree(ROOT / "conditions" / STACK, folder, ignore=shutil.ignore_patterns("node_modules", "dist"))
        pg.condition = STACK
        run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=folder)
        try:
            run("npm", "run", "build", cwd=folder)
        except AdapterError as error:
            raise AdapterError("build", str(error)) from error
        run("node", "--test", "tests/shipping.test.js", cwd=folder)
        # The conventional observer queries this database and its public business tables.
        run("docker", "exec", pg.container, "createdb", "-U", "postgres", "conventional")
        port = free_port()
        env = dict(os.environ, PGHOST="127.0.0.1", PGPORT=pg.port, PGUSER="postgres",
                   PGPASSWORD="fixture-only", PGDATABASE="conventional", PORT=str(port))
        seed_path = output / "seed.json"
        seed_path.write_text(json.dumps(seed))
        command = ["node", "dist/server.js"]
        run(*command, "--seed", str(seed_path), cwd=folder, env=dict(env, FULFILLMENT_SETUP="1"))
        url = f"http://127.0.0.1:{port}"
        with host(command, folder, output, env) as process:
            wait(process, lambda: listening(port), "Node readiness")
            phase = "HTTP contract"
            try:
                observations = suite["exercise"](url)
                phase = "inventory invariants"
                sequences = invariants.exercise(suite["Client"], url, lambda seed_id: invariants.observe(
                    capture, pg.container, "conventional", seed_id), output)
            except AssertionError as error:
                raise ObservationFailure(phase, error) from error
            routes = packing_routes(suite["Client"](url), packing)
            history = lifecycle(suite["Client"](url), paths, oracle)
        pg.report({STACK: dict(node=capture("node", "--version"), observations=observations,
                               invariants=sequences, lifecycle=history, packing=routes)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    verify(parser.parse_args().output.resolve())
