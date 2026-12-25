"""Exercise W3 across an abrupt restart with only one of two credentials rotated."""

import argparse
from contextlib import contextmanager
import base64
import json
from pathlib import Path
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "subscriptions"))
from qualify_subscriptions import (CASES, URLS, WrongObservation, attempts, exercise, expect,
                                   external_service, restored, t)

FILE = "/tmp/signing.json"


def credential(label):
    """Generate an ephemeral key for a single subscriber in one phase."""
    return dict(keyId=label, secret=base64.b64encode(secrets.token_bytes(32)).decode())


def provision(container, path, config):
    """Write temporary credentials via stdin without disclosing them in arguments or reports."""
    subprocess.run(["docker", "exec", "-i", container, "sh", "-ec", 'umask 077; cat > "$1"', "keys", path],
                   input=json.dumps(config).encode(), check=True, timeout=10)


def audit(rows, customer):
    """Require the active label in each phase and identical replay bytes for every receipt."""
    identities = {}
    for row in rows:
        expected = "new" if customer == "a" and row["ack"] else "initial"
        expect("signing/key", row["label"], expected)
        digest, phases = identities.setdefault(row["key"], (row["digest"], set()))
        expect("signing/bytes", row["digest"], digest)
        phases.add(row["ack"])
    for _, phases in identities.values():
        expect("signing/replayed", sorted(phases), [False, True])
    return len(identities)


@contextmanager
def signed_receivers(host, active):
    """Provide two independently provisioned W3 inboxes through sender replacement."""
    inbox = HERE.parent / "receiver.py"
    verifier = HERE / "signed.py"
    with external_service(host, verifier, 8184, modules=[inbox]) as a, external_service(
            host, HERE / "peer.py", 8185, modules=[inbox, verifier]) as b:
        receivers = dict(a=a, b=b)
        for key, receiver in receivers.items():
            provision(receiver, "/tmp/active.json", active[key])
        yield receivers


def qualify(arm, parent, work):
    """Verify both signed event types through the inherited W2 crash and recovery schedule."""
    settings, expected = CASES["shared-shipment"]
    subscribers = [dict(id=key, url=URLS[key], granted=grant, requested=choice)
                   for key, (grant, choice) in zip(URLS, settings)]
    active = {key: credential("initial") for key in URLS}
    with restored(arm, parent, work, subscribers, configure=lambda host: provision(host, FILE, active),
                  WEBHOOK_SIGNING_FILE=FILE) as (host, runtime, database, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, active) as receivers:
            def rotate():
                """Replace A's key only while the sender is down and both receipts are outstanding."""
                active["a"] = credential("new")
                provision(receivers["a"], "/tmp/active.json", active["a"])
                provision(host, FILE, active)

            result = exercise(host, runtime, receivers, expected, on_restart=rotate)
            for name, receiver in receivers.items():
                result[name]["verifiedReplays"] = audit(attempts(receiver), name)
    return dict(kind="passed", source=t.digest(work), database=database, customers=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        report = qualify(args.arm, args.parent.resolve(), args.work.resolve())
    except WrongObservation as error:
        report = error.result
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        report = dict(kind="setup", detail=str(error)[-1000:])
    t.record(args.output, report)
    print(report)
    raise SystemExit(report["kind"] != "passed")
