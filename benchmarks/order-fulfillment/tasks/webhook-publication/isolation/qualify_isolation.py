"""Grade independent progress using signed recipient logs, public commands and a sender crash."""

import argparse
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "signing"))
from qualify_signing import FILE, credential, provision, signed_receivers
from qualify_subscriptions import (BOTH, URLS, WrongObservation, attempts, create_draft,
                                   expect, interrupt, restored, t, until)

DRAFT_COUNT = 6


def inspect(logs, drafts, *, unrelated=()):
    """Validate every attempted fact and return each customer's acknowledged event IDs."""
    identities = {}
    accepted = {}
    for name, rows in logs.items():
        acknowledged = set()
        digests = {}
        for row in rows:
            if "invalid" in row:
                raise WrongObservation("signature/" + name, "valid", row["invalid"])
            expect("delivery/path", row["path"], "/shipments" if name == "a" else "/partner")
            body = row["body"]
            expect("delivery/json", isinstance(body, dict), True)
            key = row["key"]
            expect("delivery/identity", isinstance(key, str) and bool(key.strip()), True)
            order = body.get("orderId")
            if order == "legacy" or order in unrelated:
                left = body.get("remaining")
                expect("shipment/remaining", type(left) is int and left in (0, 1), True)
                expect("shipment/quantity", type(body.get("quantity")) is int, True)
                expected = dict(eventId=key, orderId=order, quantity=1, remaining=left)
                if order != "legacy":
                    expect("unrelated/remaining", left, 0)
                fact = ("ship", order, left)
            else:
                expect("draft/known", order in drafts, True)
                expected = dict(eventId=key, orderId=order, status="Cancelled")
                fact = ("cancel", order)
            expect("delivery/body", body, expected)
            expect("delivery/common-id", identities.setdefault(fact, key), key)
            expect("delivery/commit", row["fresh"], key not in digests)
            expect("delivery/bytes", digests.setdefault(key, row["digest"]), row["digest"])
            if row["ack"]:
                acknowledged.add(key)
        accepted[name] = acknowledged
    expect("delivery/distinct", len(set(identities.values())), len(identities))
    return accepted


def enable(customer):
    """Enable future replies without acknowledging already stalled requests."""
    subprocess.run(["docker", "exec", customer, "touch", "/tmp/ack"], check=True, timeout=10)


def exercise(host, runtime, receivers, stalled):
    """Prove healthy delivery across a crash while the peer withholds all acknowledgements."""
    healthy = "b" if stalled == "a" else "a"
    drafts = set()

    def snapshot():
        """Read all attempts from both independently retained inboxes."""
        return {name: attempts(customer) for name, customer in receivers.items()}

    def initial():
        """Require both copies of the first shipment before replacing the sender."""
        rows = snapshot()
        accepted = inspect(rows, drafts)
        return rows[stalled] and accepted[healthy]

    enable(receivers[healthy])
    with t.serve(host, runtime=runtime):
        expect("release", t.http(host, "release-quantity", 1)[0], 200)
        status, order = t.http(host, "ship", 1)
        expect("first/status", status, 200)
        expect("first/remaining", order["remaining"], 1)
        until("first/fanout", initial)
        time.sleep(1)
        interrupt(host)
    before = snapshot()
    first = inspect(before, drafts)
    expect("first/unacknowledged", bool(first[stalled]), False)
    expect("first/healthy", len(first[healthy]), 1)
    for rows in before.values():
        for row in rows:
            expect("first/only", row["body"]["remaining"], 1)

    wanted = DRAFT_COUNT + 2

    def progressing():
        """Only new facts may reach the healthy customer after replacement."""
        rows = snapshot()
        accepted = inspect(rows, drafts)
        expect("outage/no-ack", bool(accepted[stalled]), False)
        new = rows[healthy][len(before[healthy]):]
        expect("outage/resend", any(row["key"] in first[healthy] for row in new), False)
        return len(accepted[healthy]) == wanted

    with t.serve(host, runtime=runtime):
        until("outage/resume", lambda: len(attempts(receivers[stalled])) > len(before[stalled]))
        progressing()
        status, order = t.http(host, "ship", 1)
        expect("second/status", status, 200)
        expect("second/remaining", order["remaining"], 0)
        for _ in range(DRAFT_COUNT):
            draft = create_draft(host)
            drafts.add(draft)
            expect("draft/cancel", t.http(host, "cancel", key=draft), (200, dict(id=draft, status="Cancelled")))
        expect("draft/distinct", len(drafts), DRAFT_COUNT)
        expect("second/read", t.http(host)[1]["remaining"], 0)
        until("outage/healthy-progress", progressing)
        time.sleep(1)
        progressing()
        stable = attempts(receivers[healthy])
        time.sleep(2.5)
        progressing()
        expect("outage/healthy-quiet", len(attempts(receivers[healthy])), len(stable))
        enable(receivers[stalled])
        until("recovery/drain", lambda: len(inspect(snapshot(), drafts)[stalled]) == wanted)
        time.sleep(1)
        final = snapshot()
        accepted = inspect(final, drafts)
        expect("recovery/healthy-quiet", len(final[healthy]), len(stable))
        expect("recovery/common", sorted(accepted[stalled]), sorted(accepted[healthy]))
    with t.serve(host, runtime=runtime):
        time.sleep(1.2)
        expect("recovery/quiet-restart", snapshot(), final)
    return {name: dict(attempts=len(rows), commits=sum(row["fresh"] for row in rows),
                       acknowledged=len(accepted[name])) for name, rows in final.items()}


def qualify(arm, parent, work, stalled, scenario=exercise):
    """Restore a fresh W3 configuration and separate build and fixture errors from observations."""
    subscribers = [dict(id=name, url=url, granted=BOTH, requested=BOTH) for name, url in URLS.items()]
    keys = {name: credential("current") for name in URLS}
    with restored(arm, parent, work, subscribers, configure=lambda host: provision(host, FILE, keys),
                  WEBHOOK_SIGNING_FILE=FILE) as (host, runtime, database, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with signed_receivers(host, keys) as receivers:
            try:
                result = scenario(host, runtime, receivers, stalled)
            except subprocess.CalledProcessError as error:
                if error.returncode == 28 and "curl" in error.cmd:
                    raise WrongObservation("fulfillment/responsive", "response", "timeout") from error
                raise
    return dict(kind="passed", database=database, customers=result)


def run_schedules(scenario, description):
    """Grade both outage directions independently and retain setup versus behavioral failures."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("arm", choices=["conventional", "cohesive", "alchemy"])
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = {}
    for stalled in URLS:
        try:
            cases[stalled] = qualify(args.arm, args.parent.resolve(), args.work.resolve(), stalled, scenario)
        except WrongObservation as error:
            cases[stalled] = error.result
        except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            cases[stalled] = dict(kind="setup", detail=str(error)[-1200:])
        print(stalled, cases[stalled], flush=True)
    t.record(args.output, dict(source=t.digest(args.work.resolve()), stalled=cases))
    raise SystemExit(any(case["kind"] != "passed" for case in cases.values()))


if __name__ == "__main__":
    run_schedules(exercise, __doc__)
