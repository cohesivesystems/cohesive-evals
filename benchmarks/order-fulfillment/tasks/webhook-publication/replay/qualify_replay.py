"""Verify W9 from controlled orders and independently signed customer ledgers."""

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
from qualify_filters import (FILE, SHIP, VERSIONS, WrongObservation, attempts, check_event, check_wire,
                             command, create_draft, credential, enable, expect, histories, independent_order,
                             interrupt, operation, provision, restored, settings, ship, signed_receivers, t, until)

# The second shipment is the exclusive anchor. B never receives either cancellation.
PAST = {"older", "anchor", "partial", "cancel", "historical"}
LIVE = {"last", "other", "cancel-live"}
CASES = {
    "all": ("partial", {"partial", "historical", "last", "other"}),
    "final": ("historical", {"historical", "last", "other"}),
}


def inspect(rows, customer, facts, ids, allowed, held=None):
    """Validate every observed attempt, counting even duplicates with a valid signature."""
    groups = {}
    confirmed = set()
    for row in rows:
        check_wire(row, customer, "current")
        body = row["body"]
        expect("event/shape", isinstance(body, dict), True)
        order = body.get("orderId")
        data = body if customer == "a" else body.get("data")
        expect("event/data", isinstance(data, dict), True)
        remaining = data.get("remaining" if customer == "a" else "outstandingUnits")
        label = facts.get((order, remaining))
        expect("event/known", label is not None, True)
        expect(f"audience/{customer}/{label}", label in allowed, True)
        if customer == "a":
            expect("existing/duplicate-send", label in groups, False)
            ids.setdefault(label, row["key"])
        else:
            expect("replay/original-id", row["key"], ids.get(label))
            if label == "last" and "partial" in allowed:
                expect("replay/overtaken", "partial" in confirmed, True)
        group = groups.setdefault(label, [])
        if group:
            expect("replay/unexpected-retry", label == held and label not in confirmed, True)
        group.append(row)
        check_event({customer: group}, VERSIONS, "current", order, remaining)
        if row["ack"]:
            confirmed.add(label)
    expect("event/distinct", len(set(ids.values())), len(ids))
    return confirmed, {label: len(group) for label, group in groups.items()}


def enrolled(runtime, case, anchor, grant):
    """Add B without changing A or any persisted data. Omit a missing grant entirely."""
    customers = settings(("all", case))
    customers[1]["replayAfter"] = anchor
    if grant is not None:
        customers[1]["historyAfter"] = grant
    value = "WEBHOOK_SUBSCRIPTIONS=" + json.dumps(customers)
    return replace(runtime, program=("env", value, *runtime.program))


def reject_invalid(host, runtime, ids, snapshot):
    """Test fail-closed provisioning before giving B a valid replay grant."""
    before = snapshot()
    anchor = ids["anchor"]
    unknown = "00000000-0000-0000-0000-000000000000"
    for label, request, grant in (("earlier", ids["older"], anchor), ("missing", anchor, None),
                                  ("unknown", unknown, unknown)):
        invalid = enrolled(runtime, "final", request, grant)
        result = command(host, "timeout", "-k", "1", "6", *invalid.program, *invalid.listen,
                         check=False, timeout=10)
        expect("grant/" + label, result.returncode not in (0, 124, 125, 126, 127, 137), True)
        expect("grant/side-effects", snapshot(), before)


def exercise(host, runtime, receivers, case):
    """Hold a past reply across new commits and a sender crash, then verify the complete trace."""
    held, eligible = CASES[case]
    facts, ids = {}, {}
    others = []

    def snapshot():
        """Read both receiver logs in full, including attempts that failed authentication."""
        return {name: attempts(receiver) for name, receiver in receivers.items()}

    def single(label):
        """Ship one independent order and record its externally assigned identity."""
        independent_order(host, others)
        facts[others[-1], 0] = label

    def cancel(label):
        """Create a denied-topic witness for B."""
        draft = create_draft(host)
        expect("cancel", t.http(host, "cancel", key=draft)[0], 200)
        facts[draft, None] = label

    def settled(labels):
        """A is the sole identity witness. No extra attempts may be hidden by deduplication."""
        return inspect(attempts(receivers["a"]), "a", facts, ids, labels)[0] == labels

    enable(receivers["a"])
    with t.serve(host, runtime=runtime):
        single("older")
        single("anchor")
        expect("grant/quantity", t.http(host, "release-quantity", 1)[0], 200)
        ship(host, "legacy", 1)
        facts["legacy", 1] = "partial"
        cancel("cancel")
        single("historical")
        until("existing/settled", lambda: settled(PAST))
        time.sleep(.6)
        prior = histories(host, {"a": PAST}, ids)
        expect("before/empty", attempts(receivers["b"]), [])

    if case == "final":
        reject_invalid(host, runtime, ids, snapshot)
    provision(receivers["b"], "/tmp/hold.json", dict(eventId=ids[held]))
    active = enrolled(runtime, case, ids["anchor"], ids["anchor"])

    def blocked():
        """Count attempts while refusing an early acknowledgement or out-of-order successor."""
        ack, counts = inspect(attempts(receivers["b"]), "b", facts, ids, eligible, held)
        expect("gate/closed", held in ack, False)
        return ack, counts.get(held, 0)

    with t.serve(host, runtime=active):
        until("replay/start", lambda: blocked()[1])
        ship(host, "legacy", 0)
        facts["legacy", 0] = "last"
        single("other")
        cancel("cancel-live")
        until("existing/live", lambda: settled(PAST | LIVE))
        ready = eligible - {held}
        if held == "partial":
            ready = ready - {"last"}
        until("overlap/progress", lambda: blocked()[0] == ready)
        time.sleep(.8)
        before = blocked()[1]
        interrupt(host)

    cut = blocked()[1]
    with t.serve(host, runtime=active):
        until("restart/retry", lambda: blocked()[1] > cut)
        enable(receivers["b"])

        def drained():
            """Require the exact authorized set and the original ID on every historical and live event."""
            return inspect(attempts(receivers["b"]), "b", facts, ids, eligible, held)[0] == eligible

        until("replay/drain", drained)
        time.sleep(.8)
        expect("existing/complete", settled(PAST | LIVE), True)
        final = snapshot()
        ack, counts = inspect(final["b"], "b", facts, ids, eligible, held)
        expect("replay/complete", sorted(ack), sorted(eligible))
        history = histories(host, {"a": PAST | LIVE, "b": eligible}, ids)
        for pair, entries in prior.items():
            expect("existing/history", history[pair], entries)
        for pair, entries in history.items():
            expect("attempts/observed", len(entries), 1 if pair[0] == "a" else counts[pair[1]])
        expect("operator/unauthorized", operation(host, "b", ids[held], send=True, auth="invalid")[0], 401)

    with t.serve(host, runtime=active):
        time.sleep(1.2)
        expect("restart/quiet", snapshot(), final)
        expect("restart/balance", t.http(host)[1]["remaining"], 0)
    return dict(existingAttempts=len(final["a"]), newAttempts=counts, held=held, beforeCrash=before,
                concurrent=sorted(ready), excluded=sorted((PAST | LIVE) - eligible),
                newCommits=sum(row["fresh"] for row in final["b"]), quietRestart=True)


def qualify(arm, parent, work, case):
    """Grade one restored database and distinguish compilation failures from behavioral checks."""
    keys = {name: credential("current") for name in VERSIONS}
    with restored(arm, parent, work, settings(("all", case))[:1],
                  configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE, WEBHOOK_OPERATOR=secrets.token_hex(24)) as (host, runtime, db, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, keys) as receivers:
            result = exercise(host, runtime, receivers, case)
    return dict(kind="passed", database=db, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    outcomes = {}
    for case in CASES:
        try:
            outcomes[case] = qualify(args.arm, args.parent.resolve(), args.work.resolve(), case)
        except WrongObservation as error:
            outcomes[case] = error.result
        except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            outcomes[case] = dict(kind="setup", detail=str(error)[-1000:])
        print(case, outcomes[case], flush=True)
    t.record(args.output, dict(source=t.digest(args.work.resolve()), schedules=outcomes))
    raise SystemExit(any(result["kind"] != "passed" for result in outcomes.values()))
