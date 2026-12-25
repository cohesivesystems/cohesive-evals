"""Requalify the P4 application with only the published SDK and delivery column changed."""

import argparse
from functools import partial
from pathlib import Path
import shutil
from unittest.mock import patch

from verify_offline import HERE, grade, p1, p2, p3, p4
from inspect_fallback import inspect_effects
from sdk_release import upgrade

SDK = "b4cdb08cd0644c3d73f19fc6808ab2e26f3332c8"
MANIFEST = "57239bbfdd8b4182d159dcfd905c1bf6092cee5e9cf137f0272eca942ed4a8bb"


def qualify(original, handoff, feed, output):
    """Require the negative control and original tree, then grade isolated restores of the same upgrade."""
    source = p4.HERE / "cohesive-results.json"
    parent = p1.read_json(source)
    control = p1.read_json(HERE / "before.json")
    if control["parent"] != p1.sha(source) or control["grader"] != p1.sha(HERE / "verify_offline.py"):
        raise ValueError("The offline control or original grade changed")
    if control["result"].get("assertion") != "original-contacted" or control["result"]["kind"] != "behavioral":
        raise ValueError("Expected a refusal replay on the old SDK")
    if p3.digest(original) != parent["application"] or p1.read_json(handoff / "pin.json") != parent["handoff"]:
        raise ValueError("Changed P4 application or handoff")
    for name, digest in parent["inputs"].items():
        if p1.sha(p4.HERE / name) != digest:
            raise ValueError("Changed P4 input " + name)
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    upgrade(work, feed, parent["sdk"]["revision"][:8], MANIFEST)
    with (work / "routing.sql").open("ab") as stream:
        stream.write((HERE / "migrate.sql").read_bytes())
    paths = ["before.json", "verify_offline.py", "migrate.sql", "qualify_durable.py", "../Inspect.cs",
             "../../compensation/inspect_effects.py", "../cohesive-results.json"]
    report = dict(arm="cohesive", parent=parent["application"], application=p3.digest(work),
                  sdk=dict(revision=SDK, manifest=MANIFEST), handoff=parent["handoff"],
                  inputs={name: p1.sha(HERE / name) for name in paths})
    schedules = [("offline", grade), ("fallback", p4.grade), ("capabilities", p3.grade),
                 ("preferences", p2.grade), ("compensation", partial(p2.grade, retained=True))]
    with p2.runtime("cohesive"):
        for label, evaluate in schedules:
            result = evaluate("cohesive", work, handoff, report["handoff"])
            p1.dump(output / (label + ".json"), result)
            print(label, result, flush=True)
            if result["kind"] != "passed":
                raise RuntimeError(result)
            report[label] = result
        with patch.object(inspect_effects, "HERE", p4.HERE):
            inspect_effects.inspect(work, report)
        report["inspected"] = [p1.NORTH, p1.SOUTH]
    if p3.digest(work) != report["application"]:
        raise RuntimeError("Application changed during qualification")
    p1.dump(output / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("original", "handoff", "feed", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    qualify(args.original.resolve(), args.handoff.resolve(), args.feed.resolve(), args.output.resolve())
