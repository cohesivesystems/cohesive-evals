"""Run shared fulfillment checks through packing and persisted lifecycle paths against the trusted TypeScript baseline."""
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

sys.path.insert(0, str(ROOT / "evolution"))
import harness

STACKS = ("conventional-typescript", "effect", "alchemy", "alchemy-native")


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
    for state, actions in packing.TABLE.items():
        for action in actions:
            key = f"routes-{state}-{action}"
            expected, status = packing.decision(key, state, action)
            observed = client.request("POST", f"/orders/{key}/{action}")
            persisted = client.request("GET", f"/orders/{key}")
            if observed != expected or persisted != (200, {"id": key, "status": status}):
                raise ObservationFailure(key, (observed, persisted, expected, status))
            checks.append(key)
    for action in packing.TABLE["Draft"]:
        observed = client.request_bytes("POST", f"/orders/missing/{action}")
        if observed != (404, b""):
            raise ObservationFailure(f"missing-{action}", observed)
        checks.append(f"missing-{action}")
    return checks


def verify(output, stack, reference=None):
    """Seed a disposable PostgreSQL database and record independent checks on a local build."""
    suite = harness.load("baseline_http", ROOT / "conditions/conventional/tests/contract_tests.py")
    client = suite.Client
    # Preserve the G0 assertions after checking the neutral limit on older inventory views.
    suite.Client = harness.consumer_client(client, "packed")
    profiles = harness.selected_profiles("packed")
    oracle = runpy.run_path(str(ROOT / "lifecycle-sequences/grade.py"))
    paths = oracle["coverage"]()
    extra = invariants.fixture()
    seed = {key: values + extra[key] for key, values in suite.SEED.items()}
    seed["orders"].extend(dict(id=f"path-{i}", status="Submitted", remaining=3) for i in range(len(paths)))
    for profile in profiles:
        for data in (profile["checks"].fixture(), profile["visible"].SEED):
            for key, rows in data.items():
                seed[key].extend(rows)
    packing = profiles[-1]["checks"].TABLE
    seed["orders"].extend(dict(id=f"routes-{state}-{action}", status=state)
                          for state, actions in packing.items() for action in actions)
    with verification_run(output, "ts-orders", ObservationFailure) as pg, tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / stack
        if reference:
            # Host-side npm is only for the reviewed references pinned by the audit.
            from cohesive_evals.harness.sandbox import files

            audit = ROOT / "campaigns/alchemy-warehouse-340/results.json"
            checkpoint = json.loads((reference / "checkpoint.json").read_text())
            if checkpoint.get("kind") != "passed" or checkpoint.get("mode") != "reference":
                raise ValueError("Only passing reference checkpoints can run on the host")
            pin = json.loads(audit.read_text())[stack][checkpoint["task"]]["source"]
            shutil.copytree(reference / "work", folder)
            if checkpoint["arm"] != stack or checkpoint["source"] != pin or files(folder) != pin:
                raise ValueError("Expected the exact qualified warehouse reference")
        elif stack == "alchemy-native":
            # The native condition is a checked overlay on the raw catalog, not a standalone tree.
            sys.path.insert(0, str(ROOT / "tasks/driver"))
            from participant import stage_native

            stage_native(folder)
        else:
            shutil.copytree(ROOT / "conditions" / stack, folder, ignore=shutil.ignore_patterns("node_modules", "dist"))
        pg.condition = stack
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
        if reference:
            run(*command, "--migrate", cwd=folder, env=env)
        url = f"http://127.0.0.1:{port}"
        results = {}
        checkers = {}
        with host(command, folder, output, env) as process:
            wait(process, lambda: listening(port), "Node readiness")
            phase = "HTTP contract"
            try:
                observations = suite.exercise(url)
                phase = "inventory invariants"
                sequences = invariants.exercise(suite.Client, url, lambda seed_id: invariants.observe(
                    capture, pg.container, "conventional", seed_id), output)
                for profile in profiles:
                    phase = profile["name"]
                    consumer = harness.consumer_client(client, "packed", phase)
                    visible = profile["visible"].exercise(consumer, url)
                    checker = profile["checks"].Checks(
                        consumer, url,
                        lambda name=phase: harness.observe(pg.container, "conventional", name, "packed"),
                        output,
                    )
                    checkers[phase] = checker
                    results[phase] = dict(visible=visible, **checker.run())
            except AssertionError as error:
                raise ObservationFailure(getattr(error, "assertion", phase), error) from error
            routes = packing_routes(client(url), profiles[-1]["checks"])
            history = lifecycle(client(url), paths, oracle)
        # Reuse the same endpoint and persisted database, without carrying host-local receipts.
        with host(command, folder, output, env) as process:
            wait(process, lambda: listening(port), "Node restart")
            for name, checker in checkers.items():
                try:
                    checker.after_restart()
                except AssertionError as error:
                    raise ObservationFailure(getattr(error, "assertion", name), error) from error
                results[name].update(commands=len(checker.trace), cleanRestartVerified=True)
        pg.report({stack: dict(node=capture("node", "--version"), observations=observations,
                               invariants=sequences, lifecycle=history, packing=routes, evolution=results)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--condition", choices=STACKS, default=STACKS[0])
    parser.add_argument("--reference", type=Path, help="Trusted warehouse qualification directory with pinned source")
    args = parser.parse_args()
    verify(args.output.resolve(), args.condition, args.reference)
