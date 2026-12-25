"""Grade W5 shipment order by observing signed attempts and replies at each receiver."""

from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "isolation"))
from qualify_isolation import (attempts, create_draft, enable, expect, inspect, interrupt,
                               provision, run_schedules, t, until)


def verify_order(logs, others, *, blocked=None, prior=None):
    """Reject overtaking, an accidental open gate or replay of settled work after replacement."""
    accepted = inspect(logs, (), unrelated=others)
    for name, rows in logs.items():
        first_ack = False
        settled = set() if prior is None else {r["key"] for r in prior[name] if r["ack"]}
        cut = 0 if prior is None else len(prior[name])
        for index, row in enumerate(rows):
            if index >= cut:
                expect("restart/repeated-settled", row["key"] in settled, False)
            body = row["body"]
            if body["orderId"] != "legacy":
                continue
            if body["remaining"] == 1:
                if blocked == name:
                    expect("gate/held", row["ack"], False)
                first_ack |= row["ack"]
            else:
                expect("sequence/first-ack-before-second-attempt", first_ack, True)
    return accepted


def ship(host, order, remaining):
    """Check both the successful command and its post-shipment balance."""
    status, body = t.http(host, "ship", 1, key=order)
    expect("ship/status", status, 200)
    expect("ship/balance", body["remaining"], remaining)


def independent_order(host, others):
    """Ship a new one-unit order through the same topic and recipient pair."""
    order = create_draft(host)
    expect("other/fresh", order in others or order == "legacy", False)
    others.append(order)
    for action in ("submit", "pack"):
        expect("other/" + action, t.http(host, action, key=order)[0], 200)
    ship(host, order, 0)


def trace(rows, others):
    """Expose attempt order and actual 204s without retaining random order IDs or keys."""
    result = []
    for row in rows:
        body = row["body"]
        if body["orderId"] == "legacy":
            label = "first" if body["remaining"] == 1 else "second"
        else:
            label = "other-" + str(others.index(body["orderId"]) + 1)
        result.append(label + ("/204" if row["ack"] else "/held"))
    return result


def exercise(host, runtime, receivers, stalled):
    """Stall one shipment through sender replacement and prove peer and unrelated progress."""
    healthy = "a" if stalled == "b" else "b"
    others = []
    before = None

    def snapshot():
        """Read receiver logs without inspecting sender state."""
        return {name: attempts(customer) for name, customer in receivers.items()}

    def progress():
        """Return verified facts while the selective acknowledgement hold is active."""
        rows = snapshot()
        accepted = verify_order(rows, others, blocked=stalled, prior=before)
        retries = sum(r["body"]["orderId"] == "legacy" for r in rows[stalled])
        return accepted, retries

    def initial():
        """Both customers must have seen exactly the first legacy fact."""
        accepted, count = progress()
        return count and len(accepted[healthy]) == 1

    def independent():
        """The other order must reach both customers while the peer also receives the successor."""
        accepted, count = progress()
        return (count >= 2 and len(accepted[healthy]) == 2 + len(others)
                and len(accepted[stalled]) == len(others))

    provision(receivers[stalled], "/tmp/hold.json", dict(orderId="legacy", remaining=1))
    enable(receivers[healthy])
    with t.serve(host, runtime=runtime):
        expect("grant", t.http(host, "release-quantity", 1)[0], 200)
        ship(host, "legacy", 1)
        until("first/fanout", initial)
        ship(host, "legacy", 0)
        independent_order(host, others)
        until("blocked/independent-progress", independent)
        time.sleep(1)
        interrupt(host)

    before = snapshot()
    verify_order(before, others, blocked=stalled)
    held = sum(r["body"]["orderId"] == "legacy" for r in before[stalled])
    with t.serve(host, runtime=runtime):
        until("restart/retry-first", lambda: progress()[1] > held)
        expect("restart/balance", t.http(host)[1]["remaining"], 0)
        independent_order(host, others)
        until("restart/independent-progress", independent)
        gated = snapshot()
        verify_order(gated, others, blocked=stalled, prior=before)
        enable(receivers[stalled])

        def drained():
            """Both customers must acknowledge all four distinct events."""
            accepted = verify_order(snapshot(), others, prior=before)
            return all(len(keys) == 4 for keys in accepted.values())

        until("release/drain", drained)
        time.sleep(1)
        final = snapshot()
        verify_order(final, others, prior=before)
    with t.serve(host, runtime=runtime):
        time.sleep(1.2)
        expect("restart/quiet", snapshot(), final)
    return {name: dict(beforeCrash=len(before[name]), beforeRelease=len(gated[name]),
                       trace=trace(rows, others), commits=sum(r["fresh"] for r in rows))
            for name, rows in final.items()}


if __name__ == "__main__":
    run_schedules(exercise, __doc__)
