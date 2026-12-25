"""Stage the exact P3 trees and grade the P4, P3, P2 and compensation schedules on separate restores."""

import argparse
from functools import partial
from pathlib import Path
import shutil
import subprocess

from predecessor import inputs, verify
from verify_fallback import HERE, grade, p1, p2, p3
from sdk_release import upgrade

SDK = "f673f357b007c1789e00d07e8366fdc6961c6f69"
MANIFEST = "b6732bbd9164b603c7cbb5bf9bcbad7fdb5b96e3113b01ee922a3bbcc8931997"


def qualify(arm, original, handoff, output, control, feed):
    """Fail closed on a changed parent or control. Keep individual observations even on failure."""
    parent = verify(arm, original, handoff)
    baseline = p1.read_json(control)
    if baseline["application"] != parent["application"] or baseline["inputs"] != inputs(arm):
        raise ValueError("Mismatched P3 control")
    if baseline["result"]["kind"] != "behavioral" or baseline["result"].get("assertion") != "alternate-commit":
        raise ValueError("Expected the missing fallback behavior")
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    delta = arm + ".patch"
    subprocess.run(["git", "apply", "--no-index", str(HERE / delta)], cwd=work, check=True)
    pin = parent["handoff"]
    paths = [delta, "qualify_fallback.py", "../capabilities/verify_capabilities.py",
             "../preferences/verify_preferences.py", "../compensation/verify_compensation.py",
             "../compensation/release_provider.py", "../qualify_routing.py", "../observed_provider.py",
             "../../partner-reservation/provider.py"]
    report = dict(arm=arm, parent=parent["application"], handoff=pin, control=baseline["result"])
    if arm == "cohesive":
        upgrade(work, feed, "eb5d7057", MANIFEST)
        report["sdk"] = dict(revision=SDK, manifest=MANIFEST)
        paths.append("../../driver/sdk_release.py")
    report["application"] = p3.digest(work)
    report["inputs"] = inputs(arm) | {name: p1.sha(HERE / name) for name in paths}
    with p2.runtime(arm):
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                p2.native.build_tests(host, build)
        for label, evaluate in (("fallback", grade), ("capabilities", p3.grade),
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
