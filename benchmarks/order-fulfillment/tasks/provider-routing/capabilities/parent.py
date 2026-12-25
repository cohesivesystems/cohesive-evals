"""Check a P2 reference and require the exact new capability failure before grading P3."""

import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "preferences"))
import qualify_preferences as p2
from qualify_preferences import digest, p1
import verify_capabilities as checks


def verify(arm, original, handoff):
    """Require the application, prior evidence inputs and original recovery stores to match."""
    source = p2.HERE / (arm + "-results.json")
    parent = p1.read_json(source)
    if digest(original) != parent["application"] or p1.read_json(handoff / "pin.json") != parent["handoff"]:
        raise ValueError("Unexpected P2 application or handoff")
    for name, expected in parent["inputs"].items():
        if p1.sha(source.parent / name) != expected:
            raise ValueError("Changed P2 input " + name)
    return parent


def grade(arm, app, handoff, pin):
    """Apply the same P3 checks to each stack, selecting only its inherited archive."""
    archive = handoff.parent / "single" if arm == "alchemy" else p1.TASKS / "payment/evidence" / arm
    return checks.grade(app, archive, handoff, pin)


def control(arm, original, handoff, output):
    """An unchanged parent must commit at the incapable preferred provider, not simply time out."""
    parent = verify(arm, original, handoff)
    with p2.runtime(arm):
        result = grade(arm, original, handoff, parent["handoff"])
    print(arm, result, flush=True)
    if result != dict(kind="behavioral", assertion="preferred/wrong-provider", expected=0, observed=1):
        raise RuntimeError(result)
    names = ["task.md", "verify_capabilities.py", "parent.py", "../preferences/" + arm + "-results.json"]
    p1.dump(output, dict(application=parent["application"], result=result,
                         inputs={name: p1.sha(HERE / name) for name in names}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    control(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve())
