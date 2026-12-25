"""Crash after alternate commit and require recovery without contacting the first account."""

import argparse
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import verify_fallback as p4
from verify_fallback import INTENT, NORTH, SOUTH, p1, p2, p3, race, release, reservation, v1


def exercise(host, nodes, north, prior):
    """Use provider observations alone to distinguish resumed delivery from rechecking a refusal."""
    first, second = nodes[NORTH], nodes[SOUTH]
    accepted = {NORTH: north.copy(), SOUTH: []}
    p1.configure(host, NORTH, NORTH)
    with v1.serve(host, site="A"):
        p1.recover(host, nodes, accepted, NORTH, "inherited")
        order = race.create(host)
    settings = dict(reverse="unused", limited="unused")
    p4.configure(host, settings)
    p4.mode(first, "refuse")
    p1.lose_next(second, 0)
    with v1.serve(host, site="A"):
        v1.race(host, reservation(order), INTENT)
        winner = p1.committed("alternate-commit", second, [], order)
        accepted[SOUTH].append(winner)
        p1.crash(host, order)

    p4.mode(first, "offline")
    v1.fault(second, False)
    p4.configure(host, dict(settings, limited=order))
    original = p4.history(first)[1]
    previous = len(p4.history(second)[1])
    with v1.serve(host, site="A"):
        v1.within("recovery-attempt", lambda: (len(p4.history(first)[1]), len(p4.history(second)[1])),
                  lambda counts: counts != (len(original), previous))
        v1.equal("original-contacted", 0, len(p4.history(first)[1]) - len(original))
        p1.resolved(host, winner, "alternate-recovery")
        calls = p4.history(second)[1][previous:]
        v1.equal("lookup-winner", True, bool(calls) and calls[0][1:] == ["GET", winner[0]])
        v1.equal("cancel", release.ACCEPTED, race.cancel(host, order))
        proof = v1.within("winning-release", lambda: release.observe(second), lambda value: bool(value[0]))
        receipt = release.audit([winner], proof)[winner[0]]
        release.finished(host, winner, receipt)
        v1.equal("warehouse", prior, p1.retained(host))
    v1.equal("original-still-offline", 0, len(p4.history(first)[1]) - len(original))
    p4.audit(nodes, accepted, {NORTH: [order], SOUTH: []}, {order: (SOUTH, winner[0])})
    release.audit([], release.observe(first))
    release.audit([winner], release.observe(second))
    return dict(kind="passed", originalAttemptsAfterRestart=0, alternateRecovery=[op for _, op, _ in calls],
                newReservations=1, release=SOUTH, kills=1)


def grade(arm, work, handoff, pin):
    """Run the offline schedule with P4's original fixtures and failure classification."""
    with patch.object(p4, "exercise", exercise):
        return p4.grade(arm, work, handoff, pin)


def baseline(arm, work, handoff, output):
    """Replay only pinned P4 trees and distinguish the predicted negative control from setup errors."""
    source = p4.HERE / (arm + "-results.json")
    parent = p1.read_json(source)
    if p3.digest(work) != parent["application"] or p1.read_json(handoff / "pin.json") != parent["handoff"]:
        raise ValueError("Changed P4 application or handoff")
    for name, digest in parent["inputs"].items():
        if p1.sha(p4.HERE / name) != digest:
            raise ValueError("Changed P4 input " + name)
    with p2.runtime(arm):
        result = grade(arm, work, handoff, parent["handoff"])
    print(arm, result, flush=True)
    if arm == "cohesive":
        if result["kind"] != "behavioral" or result.get("assertion") != "original-contacted":
            raise RuntimeError(result)
    elif result["kind"] != "passed":
        raise RuntimeError(result)
    p1.dump(output, dict(arm=arm, application=parent["application"], parent=p1.sha(source),
                         grader=p1.sha(Path(__file__)), result=result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for arg in ("work", "handoff", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    baseline(args.arm, args.work.resolve(), args.handoff.resolve(), args.output.resolve())
