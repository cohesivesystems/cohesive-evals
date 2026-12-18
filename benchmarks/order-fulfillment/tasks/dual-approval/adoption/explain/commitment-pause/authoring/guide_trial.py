"""Repeat the second-site trial with only a developer guide and its export fingerprint changed."""
import argparse
import asyncio
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from second_site import DATA as PRIOR, baseline, dispatch_prompt, grade, ticket, verify_gate
from second_site_results import publish

DATA = baseline.FOLDER / "starter-guide"
GUIDE = "DEVELOPMENT.md"
EXPORT = "artifacts/development.json"


def stage(args):
    """Copy the sealed starter and CLI, then refresh the model export inside the author image."""
    for name in ("starter", "cli"):
        shutil.copytree(args.prior / name, args.root / name)
    starter = args.root / "starter"
    shutil.copyfile(DATA / GUIDE, starter / GUIDE)
    baseline.refresh(starter, args.root / "cli")


def check_delta(before, after):
    """Reject executable changes, stale fingerprints and any drift in the exported documents."""
    old = baseline.files(before)
    new = baseline.files(after)
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    if changed != {GUIDE, EXPORT} or new[GUIDE] != sha(DATA / GUIDE):
        raise ValueError("Expected only the published guide and refreshed export")
    expected = read_json(before / EXPORT)
    expected["inputs"][GUIDE] = new[GUIDE]
    if read_json(after / EXPORT) != expected:
        raise ValueError("Unexpected export delta")


def assignment(args):
    """Verify #369's original gates, full task, controller and substrate before using the new guide."""
    old = read_json(PRIOR / "pins.json")
    fixed = baseline.verify_original()
    if any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Controller or assignment differs from #369")
    if ticket() != old["prompt"] or baseline.POSTGRES != old["postgres"]:
        raise ValueError("Prompt or validation database changed")
    baseline.checked(args.binary, old["binary"])
    baseline.checked(args.archive / "checkpoint.json", old["checkpoint"])
    for name, digest in old["hashes"].items():
        baseline.checked(baseline.FOLDER / name, digest)
    if baseline.tool_digest(args.previous) != baseline.CLEAN:
        raise ValueError("Pre-upgrade application changed")
    if baseline.tool_digest(args.prior / "starter") != old["starter"]:
        raise ValueError("Incorrect #369 starter")
    if (baseline.qualification(args.prior, args.previous) != old["qualification"]
            or verify_gate(args.prior) != old["secondWarehouse"]):
        raise ValueError("Prior qualification changed")
    baseline.cli_mounts("cohesive", args.root / "cli", old["digest"])
    check_delta(args.prior / "starter", args.root / "starter")
    inputs = ("guide_trial.py", "second_site_results.py", "starter-guide/DEVELOPMENT.md",
              "starter-guide/protocol.md", "second-site/pins.json", "second-site/results.json")
    return dict(**fixed, prompt=old["prompt"], sdk=old["sdk"], digest=old["digest"], postgres=old["postgres"],
                previousStarter=old["starter"], starter=baseline.tool_digest(args.root / "starter"),
                hashes={name: sha(baseline.FOLDER / name) for name in inputs})


def main():
    """Pin before dispatch and require matching inputs for grading and evidence publication."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "pin", "start", "grade", "report"))
    for name in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--slot", choices=baseline.ORDER)
    args = parser.parse_args()
    if args.step == "stage":
        stage(args)
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        if baseline.smoke(args.root) != read_json(PRIOR / "smoke.json"):
            raise ValueError("Development preflight differs from #369")
        dump(path, pins)
        return
    if pins != read_json(path):
        raise ValueError("Pinned inputs changed")
    if args.step == "report":
        args.destination = args.root / "reported"
        publish(args, pins, PRIOR)
        return
    with dispatch_prompt():
        if args.step == "start":
            asyncio.run(baseline.start(args.root, args.binary, pins))
        elif args.slot:
            grade(args, pins)
        else:
            parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
