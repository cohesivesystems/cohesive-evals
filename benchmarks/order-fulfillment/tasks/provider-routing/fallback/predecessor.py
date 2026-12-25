"""Check the exact P3 applications and handoffs before exercising the new P4 schedule."""

import argparse
from pathlib import Path

from verify_fallback import HERE, grade, p1, p2, p3


def verify(arm, app, handoff):
    """Reject a changed parent tree, fixture or evidence input before evaluating behavior."""
    source = p3.HERE / (arm + "-results.json")
    report = p1.read_json(source)
    if p3.digest(app) != report["application"] or p1.read_json(handoff / "pin.json") != report["handoff"]:
        raise ValueError("Unexpected P3 application or handoff")
    for name, expected in report["inputs"].items():
        if p1.sha(source.parent / name) != expected:
            raise ValueError("Changed P3 input " + name)
    return report


def inputs(arm):
    """Fingerprint the frozen provider, schedule and parent."""
    paths = ["task.md", "verify_fallback.py", "fallback_provider.py", "alternate.py", "predecessor.py",
             "../capabilities/" + arm + "-results.json", "../capabilities/parent.py"]
    return {path: p1.sha(HERE / path) for path in paths}


def control(arm, app, handoff, output):
    """Failure must be an absent alternate commitment after refusal, never a build failure."""
    parent = verify(arm, app, handoff)
    with p2.runtime(arm):
        result = grade(arm, app, handoff, parent["handoff"])
    print(arm, result, flush=True)
    if result.get("assertion") != "alternate-commit" or result["kind"] != "behavioral":
        raise RuntimeError(result)
    p1.dump(output, dict(application=parent["application"], inputs=inputs(arm), result=result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for argument in ("app", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    control(args.arm, args.app.resolve(), args.handoff.resolve(), args.output.resolve())
