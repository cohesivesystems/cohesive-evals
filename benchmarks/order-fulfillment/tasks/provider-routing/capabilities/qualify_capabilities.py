"""Qualify one P3 delta and its retained P2 and P1 obligations from separate cold restores."""

import argparse
from pathlib import Path
import shutil
import subprocess

from parent import HERE, digest, grade, p1, p2, verify
from sdk_release import upgrade

SDK = "eb5d705726a6d65dbc003de4e8c80f829799bf32"
MANIFEST = "11525b0d06628fa7682a7c87612bee49ad7be4e0ba307dc8b92c4aefb8249fce"


def stage(arm, original, handoff, output, control, feed):
    """Require a specific P2 behavioral failure, then stage a clean application with verified inputs."""
    parent = verify(arm, original, handoff)
    baseline = p1.read_json(control)
    if baseline["application"] != parent["application"] or baseline["result"] != dict(
            kind="behavioral", assertion="preferred/wrong-provider", expected=0, observed=1):
        raise ValueError("Expected the P2 capability control")
    names = ["task.md", "verify_capabilities.py", "parent.py", "../preferences/" + arm + "-results.json"]
    if baseline["inputs"] != {name: p1.sha(HERE / name) for name in names}:
        raise ValueError("Changed control inputs")
    work = output / "work"
    output.mkdir(parents=True)
    shutil.copytree(original, work)
    delta = arm + ".patch"
    subprocess.run(["git", "apply", "--no-index", str(HERE / delta)], cwd=work, check=True)
    names.extend([delta, "qualify_capabilities.py", "../preferences/qualify_preferences.py"])
    names.extend("../preferences/" + name for name in parent["inputs"])
    if arm == "cohesive":
        upgrade(work, feed, "ec0fd873", MANIFEST)
        names.append("../../driver/sdk_release.py")
    report = dict(arm=arm, parent=parent["application"], application=digest(work),
                  handoff=parent["handoff"], control=baseline["result"],
                  inputs={name: p1.sha(HERE / name) for name in names})
    if arm == "cohesive":
        report["sdk"] = dict(revision=SDK, manifest=MANIFEST)
    return work, report


def qualify(arm, original, handoff, output, control, feed):
    """Keep the build, behavioral and retained grades separate. Seal evidence only after all pass."""
    work, report = stage(arm, original, handoff, output, control, feed)
    with p2.runtime(arm):
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                p2.native.build_tests(host, build)
        for name in ("capabilities", "preferences", "compensation"):
            if name == "capabilities":
                result = grade(arm, work, handoff, report["handoff"])
            else:
                result = p2.grade(arm, work, handoff, report["handoff"], retained=name == "compensation")
            p1.dump(output / (name + ".json"), result)
            print(arm, name, result, flush=True)
            if result["kind"] != "passed":
                raise RuntimeError(result)
            report[name] = result
    if digest(work) != report["application"]:
        raise RuntimeError("Reference changed during qualification")
    p1.dump(output / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=p2.PARENTS)
    for argument in ("original", "handoff", "output", "control"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--feed", type=Path, help="Verified SDK packages and manifest for Cohesive")
    options = parser.parse_args()
    if (options.arm == "cohesive") != bool(options.feed):
        parser.error("Supply --feed only for the Cohesive reference")
    qualify(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve(),
            options.control.resolve(), options.feed)
