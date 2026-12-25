"""Check that internal shipment reconstruction stays independent of outbound delivery."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "filters"))
from qualify_filters import (FILE, VERSIONS, WrongObservation, attempts, command, create_draft,
                             credential, enable, expect, histories, independent_order, inspect,
                             provision, restored, settings, ship, signed_receivers, t, until)


def register(host, status, *, refresh=False, auth="valid"):
    """Read or rebuild through the public operator API and distinguish missing routes from bad JSON."""
    url = "http://127.0.0.1:5088/operations/shipments" + ("/rebuild" if refresh else "")
    header = {"valid": '-H "Authorization: Bearer $WEBHOOK_OPERATOR"',
              "invalid": '-H "Authorization: Bearer incorrect"', "absent": ""}[auth]
    script = 'curl -sS --max-time 5 -w "\\n%{http_code}" ' + header + ' -X "$1" "$2"'
    response = command(host, "sh", "-ec", script, "register", "POST" if refresh else "GET", url)
    body, code = response.stdout.rsplit("\n", 1)
    expect("register/" + ("refresh" if refresh else "read") + "/" + auth, int(code), status)
    if status == 204:
        expect("register/empty", body, "")
    if status == 200:
        try:
            return json.loads(body)
        except ValueError as error:
            raise WrongObservation("register/json", "array", "invalid JSON") from error


def validate(rows, order, known, *, complete=False):
    """Compare the unordered snapshot with command facts and return the partial shipment ID."""
    facts = {(order, 0): "single", ("legacy", 1): "first"}
    if complete:
        facts["legacy", 0] = "last"
    expect("register/array", isinstance(rows, list), True)
    expect("register/count", len(rows), len(facts))
    observed = {}
    for row in rows:
        expect("register/shape", isinstance(row, dict) and set(row) == {
            "orderId", "quantity", "remaining", "eventId"}, True)
        expect("register/units", type(row["quantity"]) is int and row["quantity"] == 1 and
               type(row["remaining"]) is int and isinstance(row["orderId"], str), True)
        fact = facts.get((row["orderId"], row["remaining"]))
        expect("register/fact", fact is not None and fact not in observed, True)
        event = row["eventId"]
        expect("register/unique", isinstance(event, str) and bool(event.strip()) and
               event not in observed.values() and event != known.get("cancel"), True)
        if fact in known:
            expect("register/identity", event, known[fact])
        observed[fact] = event
    return observed["first"]


def exercise(host, runtime, receivers):
    """Witness a filtered fact through later enrollment and compare attempts across two rebuilds."""
    for receiver in receivers.values():
        enable(receiver)
    other = []
    wanted = {"a": {"single", "cancel"}, "b": set()}

    def logs():
        """Count raw signed attempts, including requests that the receivers deduplicated."""
        return {name: attempts(inbox) for name, inbox in receivers.items()}

    def settled():
        """Require exactly one successful attempt per authorized pair."""
        rows = logs()
        accepted, ids = inspect(rows, wanted, other[0], draft)
        for name, selected in wanted.items():
            expect("delivery/duplicate", len(rows[name]) <= len(selected), True)
        return ids if accepted == wanted else None

    def refresh(known, *, complete=False):
        """Assert a rebuild preserves the entire receiver log and operator attempt identities."""
        before = logs()
        prior = histories(host, wanted, known)
        register(host, 204, refresh=True)
        partial = validate(register(host, 200), other[0], known, complete=complete)
        time.sleep(.6)
        expect("rebuild/send", logs() == before, True)
        expect("rebuild/history", histories(host, wanted, known) == prior, True)
        expect("rebuild/balance", t.http(host)[1]["remaining"], 0 if complete else 1)
        return partial

    with t.serve(host, runtime=runtime):
        independent_order(host, other)
        expect("grant", t.http(host, "release-quantity", 1)[0], 200)
        ship(host, "legacy", 1)
        draft = create_draft(host)
        expect("cancel", t.http(host, "cancel", key=draft)[0], 200)
        known = until("initial/settled", settled)
        for auth in ("absent", "invalid"):
            register(host, 401, refresh=True, auth=auth)
            register(host, 401, auth=auth)
        register(host, 404)
        known["first"] = refresh(known)
        refresh(known)
        before = logs()
        prior = histories(host, wanted, known)

    subscribers = settings(("final", "all"))
    subscribers[1].update(replayAfter=known["single"], historyAfter=known["single"])
    env = "WEBHOOK_SUBSCRIPTIONS=" + json.dumps(subscribers)
    active = replace(runtime, program=("env", env, *runtime.program))
    wanted["b"].add("first")
    with t.serve(host, runtime=active):
        validate(register(host, 200), other[0], known)
        enrolled = until("replay/settled", settled)
        expect("replay/identity", enrolled, known)
        expect("replay/existing", logs()["a"] == before["a"], True)
        for pair, entries in histories(host, wanted, known).items():
            if pair in prior:
                expect("restart/history", entries, prior[pair])
        ship(host, "legacy", 0)
        for selected in wanted.values():
            selected.add("last")
        final = until("live/settled", settled)
        expect("live/original", {key: final[key] for key in known}, known)
        validate(register(host, 200), other[0], known)
        refresh(final, complete=True)
        delivered = logs()
        evidence = histories(host, wanted, final)

    with t.serve(host, runtime=active):
        validate(register(host, 200), other[0], final, complete=True)
        time.sleep(1)
        expect("restart/quiet", logs() == delivered, True)
        expect("restart/history", histories(host, wanted, final) == evidence, True)
    return dict(rebuilds=3, shipments=3, historicalIdentity=True, quietRestart=True,
                attempts={name: len(rows) for name, rows in delivered.items()})


def qualify(arm, parent, work):
    """Restore the original checkpoint and keep compiler failures distinct from failing obligations."""
    keys = {name: credential("current") for name in VERSIONS}
    with restored(arm, parent, work, settings(("final", "all"))[:1],
                  configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE, WEBHOOK_OPERATOR=secrets.token_hex(24)) as (host, runtime, db, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, keys) as receivers:
            result = exercise(host, runtime, receivers)
    return dict(kind="passed", database=db, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = qualify(args.arm, args.parent.resolve(), args.work.resolve())
    except WrongObservation as error:
        result = error.result
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error)[-1000:])
    print(result, flush=True)
    t.record(args.output, dict(source=t.digest(args.work.resolve()), **result))
    raise SystemExit(result["kind"] != "passed")
