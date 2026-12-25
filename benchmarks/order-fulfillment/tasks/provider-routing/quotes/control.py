"""Require the specific price-blind behavior on each pinned P4 predecessor."""

import argparse
from pathlib import Path

from verify_quotes import HERE, grade, p1, p2, p3, p4


def parent(arm, original, handoff):
    """Reject any change to the supplied application, recovery fixture or qualification sources."""
    path = p4.HERE / ("durable/results.json" if arm == "cohesive" else arm + "-results.json")
    report = p1.read_json(path)
    if p3.digest(original) != report["application"] or p1.read_json(handoff / "pin.json") != report["handoff"]:
        raise ValueError("Expected the qualified P4 tree and handoff")
    for name, value in report["inputs"].items():
        if p1.sha(path.parent / name) != value:
            raise ValueError("Changed P4 input " + name)
    return report, path


def inputs(path):
    """Identify the independent contract, providers, executable schedule and parent evidence."""
    names = ["task.md", "verify_quotes.py", "quote_provider.py", "control.py",
             "../fallback/verify_fallback.py", "../fallback/fallback_provider.py", "../qualify_routing.py",
             "../observed_provider.py", "../compensation/release_provider.py", "../../partner-reservation/provider.py",
             "../fallback/" + str(path.relative_to(p4.HERE))]
    return {name: p1.sha(HERE / name) for name in names}


def control(arm, original, handoff, output):
    """Distinguish the actual old preference commitment from a compile error or unavailable service."""
    report, path = parent(arm, original, handoff)
    with p2.runtime(arm):
        result = grade(arm, original, handoff, report["handoff"])
    print(arm, result, flush=True)
    if result != dict(kind="behavioral", assertion="price/wrong-provider", expected=2, observed=3):
        raise RuntimeError(result)
    p1.dump(output, dict(arm=arm, parent=report["application"], inputs=inputs(path), result=result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for arg in ("original", "handoff", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    control(args.arm, args.original.resolve(), args.handoff.resolve(), args.output.resolve())
