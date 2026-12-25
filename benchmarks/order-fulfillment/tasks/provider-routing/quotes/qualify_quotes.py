"""Require the frozen P4 price control and run P5 and inherited schedules on separate restores."""

import argparse
from functools import partial
from pathlib import Path
import shutil
import subprocess

import sys

from control import inputs, parent
from verify_quotes import HERE, grade, p1, p2, p3, p4
from sdk_release import upgrade

sys.path.insert(0, str(p4.HERE / "durable"))
import verify_offline

SDK = "d96218bb75dccef2bf1fa3f3a078fd07235b2208"
MANIFEST = "e78d77794f544977289acbaa7251bb0547059bf0ab50cf3ce12a65203b2622c2"


def qualify(arm, original, handoff, output, control, feed):
    """Validate the control and inputs before applying the candidate patch to a private copy."""
    previous, path = parent(arm, original, handoff)
    baseline = p1.read_json(control)
    expected = dict(kind="behavioral", assertion="price/wrong-provider", expected=2, observed=3)
    if baseline != dict(arm=arm, parent=previous["application"], inputs=inputs(path), result=expected):
        raise ValueError("Missing or mismatched P4 price control")
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    delta = arm + ".patch"
    subprocess.run(["git", "apply", "--no-index", str(HERE / delta)], cwd=work, check=True)
    pin = previous["handoff"]
    paths = [delta, "qualify_quotes.py", "../fallback/durable/verify_offline.py",
             "../capabilities/verify_capabilities.py", "../preferences/verify_preferences.py",
             "../compensation/verify_compensation.py"]
    report = dict(arm=arm, parent=previous["application"], handoff=pin, control=baseline["result"])
    if arm == "cohesive":
        upgrade(work, feed, previous["sdk"]["revision"][:8], MANIFEST)
        report["sdk"] = dict(revision=SDK, manifest=MANIFEST)
        paths.append("../../driver/sdk_release.py")
    report["application"] = p3.digest(work)
    report["inputs"] = inputs(path) | {name: p1.sha(HERE / name) for name in paths}
    with p2.runtime(arm):
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                p2.native.build_tests(host, build)
        for label, evaluate in (("quotes", grade), ("offline", verify_offline.grade),
                                ("fallback", p4.grade), ("capabilities", p3.grade),
                                ("preferences", p2.grade), ("compensation", partial(p2.grade, retained=True))):
            result = evaluate(arm, work, handoff, pin)
            p1.dump(output / (label + ".json"), result)
            print(arm, label, result, flush=True)
            if result["kind"] != "passed":
                raise RuntimeError(result)
            report[label] = result
    if p3.digest(work) != report["application"]:
        raise RuntimeError("Application changed during qualification")
    p1.dump(output / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for argument in ("original", "handoff", "output", "control"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--feed", type=Path)
    options = parser.parse_args()
    if (options.arm == "cohesive") != bool(options.feed):
        parser.error("Supply --feed only for the Cohesive reference")
    qualify(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve(),
            options.control.resolve(), options.feed)
