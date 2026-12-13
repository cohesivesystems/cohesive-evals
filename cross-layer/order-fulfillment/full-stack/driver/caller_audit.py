"""Grade trusted caller changes separately from single-identity durability and participant tests."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

from matched_durability import (
    DOTNET, DURABLE, OBSERVER_RUNTIME, POLICIES, SCHEDULER, SDK, carried_database, command,
    STORAGE, compiled_host, fixture_flags, durable_task_scheduler, install_observer, read_json, record, sha,
)
from native_history import HUB, recovery, restore

REPORT = DURABLE / "callers-01"
CALLERS = ("reader", "writer", "neither", "both")
COMPLETED = dict(status="Submitted", outcome="ReservedAndSubmitted")


class Client:
    """Send fixture tokens only over loopback. Keep credentials out of archived observations."""

    def __init__(self, host, tokens):
        """Bind the client to one disposable host and its independently generated tokens."""
        self.host = host
        self.tokens = tokens

    def request(self, caller, route, body=None):
        """Return HTTP status and JSON without following redirects or accepting a dropped response."""
        args = ["curl", "-sS", "--max-time", "15", "-w", "\n%{http_code}\n%header{location}",
                "-H", "Authorization: Bearer " + self.tokens[caller]]
        if body is not None:
            args.extend(["-H", "Content-Type: application/json", "-d", json.dumps(body)])
        result = command(self.host, *args, "http://127.0.0.1:5088" + route, check=False)
        if result.returncode:
            raise RuntimeError(f"Caller transport failure {result.returncode}")
        value, status, redirect = result.stdout.rsplit("\n", 2)
        if status == "403":
            recovery.expect(bool(redirect), False, "denied-location")
        try:
            return int(status), json.loads(value) if value else None
        except json.JSONDecodeError:
            recovery.expect(False, True, "invalid-json")


def check(client, db, checks, saved=None):
    """Challenge admission, retained results and physical effects with independently selected callers."""
    def expect(name, actual, expected):
        """Keep a named check and stop on a failed prerequisite without publishing response contents."""
        observation = dict(name=name, passed=actual == expected)
        if type(actual) is int:
            observation.update(status=actual, expected=expected)
        checks.append(observation)
        recovery.expect(actual, expected, name)

    def denied(name, reply):
        """Require a forbidden response without a success payload."""
        status, body = reply
        expect(name, status, 403)
        if body is not None:
            encoded = json.dumps(body).lower()
            leaked = any(key in encoded for key in ('"operationid"', '"resulturl"', '"outcome"', '/fulfillment/results/'))
            expect(name + "-redacted", leaked, False)

    intent = recovery.intent("a", 3)
    post = "/fulfillment"
    phase = "initial" if saved is None else "restart"
    if saved is None:
        denied("reader-cannot-admit", client.request("reader", post, dict(intent, quantity=1)))
        denied("unprivileged-cannot-admit", client.request("neither", post, intent))
        expect("denied-ledger", recovery.ledger(db, "cohesive"), dict(available=5, status="Draft", rows=[]))
        admission = client.request("writer", post, intent)
        expect("writer-admits", admission[0], 202)
        saved = recovery.receipt(admission)
    url = saved["resultUrl"]
    denied(phase + "-writer-cannot-read", client.request("writer", url))
    denied(phase + "-unprivileged-cannot-read", client.request("neither", url))
    deadline = time.monotonic() + 120
    reply = client.request("reader", url)
    while phase == "initial" and reply[0] == 202 and time.monotonic() < deadline:
        time.sleep(.15)
        reply = client.request("reader", url)
    expect(phase + "-reader-result", reply, (200, COMPLETED))
    denied(phase + "-writer-terminal-read", client.request("writer", url))
    denied(phase + "-reader-cannot-replay", client.request("reader", post, intent))
    denied(phase + "-conflict-private", client.request("neither", post, dict(intent, quantity=1)))
    expect(phase + "-writer-replay", client.request("writer", post, intent), (202, saved))
    expect(phase + "-both-read", client.request("both", url), (200, COMPLETED))
    expect(phase + "-ledger", recovery.ledger(db, "cohesive"),
           dict(available=2, status="Submitted", rows=[["a", "stock", 3]]))
    return saved


def audit(work, dispatch, stage):
    """Run the authorization schedule on a fresh production build and a separate evaluation host."""
    snapshot = stage / "evidence/cohesive/database.dump"
    checks = []
    evidence = {}
    try:
        with compiled_host(work, image=SDK, environment=dict(ConnectionStrings__Scheduler=HUB)) as (host, build):
            if build.returncode:
                return dict(kind="build")
            lock = STORAGE / "storage.patch" if fixture_flags(dispatch["source"])["concurrency"] else None
            evidence = install_observer(host, core_replay=True, policies=True, entry=REPORT / "Program.cs",
                                        lock_patch=lock)
            if "kind" in evidence:
                return evidence
            with (carried_database(host, snapshot, dispatch["databaseSha256"]) as db,
                  durable_task_scheduler(SCHEDULER, participant=host)):
                seed = dict(orders=[dict(id="a", status="Draft")],
                            inventory=[dict(sku="stock", available=5)], reservations=[])
                command(host, "sh", "-ec", 'echo "$1" >/tmp/seed.json', "seed", json.dumps(seed))
                command(host, "env", "FULFILLMENT_SETUP=1", *DOTNET.program, "--seed", "/tmp/seed.json")
                saved = None
                for _ in range(2):
                    tokens = {key: secrets.token_hex(24) for key in CALLERS}
                    env = [f"FIXTURE_{key}={token}" for key, token in tokens.items()]
                    runtime = replace(OBSERVER_RUNTIME, program=("env", *env, *OBSERVER_RUNTIME.program))
                    with recovery.serve(host, runtime=runtime):
                        saved = check(Client(host, tokens), db, checks, saved)
    except AssertionError as error:
        return dict(kind="behavior", checks=checks, failure=getattr(error, "assertion", "receipt"), **evidence)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        return dict(kind="setup", checks=checks, detail=type(error).__name__, **evidence)
    return dict(kind="passed", checks=checks, **evidence)


def replay(folder, destination):
    """Run a supplementary caller audit of an unchanged archived submission without model access."""
    dispatch = read_json(folder / "dispatch.json")
    patch = folder / "submission.patch"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work, _, _ = restore(root, "cohesive", dispatch, patch)
        result = audit(work, dispatch, root / "stage")
        record(destination, dict(patchSha256=sha(patch), dispatchSha256=sha(folder / "dispatch.json"), **result))
        print(folder.name, result["kind"], result.get("failure", result.get("detail", "")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", choices=sorted(p.name for p in POLICIES.glob("*") if (p / "dispatch.json").exists()))
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    replay(POLICIES / args.session, args.destination)
