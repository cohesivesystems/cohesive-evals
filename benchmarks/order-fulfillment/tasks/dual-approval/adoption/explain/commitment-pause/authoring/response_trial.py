"""Repeat the guide trial with a new SDK and CLI, leaving all previous campaigns sealed."""
import argparse
import asyncio
from contextlib import contextmanager
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import second_site as site
from second_site import baseline
from second_site_results import publish

DATA = baseline.FOLDER / "operation-results"
PRIOR = baseline.FOLDER / "starter-guide"
SDK = read_json(DATA / "sdk.json")


@contextmanager
def inputs():
    """Pass the guide starter and its inherited #369 control expectations to the original runner."""
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        # #370 reused #369 qualification because only the guide changed.
        old = read_json(PRIOR / "pins.json")
        inherited = read_json(site.DATA / "pins.json")
        if old["previousStarter"] != inherited["starter"] or old["sdk"] != inherited["sdk"]:
            raise ValueError("Incorrect parent for the guide trial")
        dump(folder / "pins.json", dict(old, qualification=inherited["qualification"]))
        (folder / "starter.patch").touch()
        for source in (baseline.DATA / "reference-host.patch", DATA / "smoke.json"):
            (folder / source.name).symlink_to(source)
        with patch.multiple(baseline, DATA=folder, ORIGINAL=folder, SDK=SDK):
            yield


def assignment(args):
    """Reject changes to the guide, task, application, schedule or controller before each step."""
    with inputs():
        pins = baseline.assignment(args)
    old = read_json(PRIOR / "pins.json")
    if site.ticket() != old["prompt"] or pins["postgres"] != old["postgres"]:
        raise ValueError("Task or validation service changed")
    if sha(args.root / "starter/DEVELOPMENT.md") != sha(PRIOR / "DEVELOPMENT.md"):
        raise ValueError("Wrong starter guide")
    pins.update(prompt=site.ticket(), previousStarter=old["starter"], secondWarehouse=site.verify_gate(args.root))
    names = ("response_trial.py", "second_site.py", "second_site_results.py", "repeat.py",
             "registration_results.py", "starter-guide/pins.json", "starter-guide/results.json",
             "starter-guide/submissions/2-source.patch",
             "second-site/pins.json", "second-site/requirement.md", "registration-trial/partition/required.patch",
             "registration-trial/submissions/1-cli.patch", "operation-results/sdk.json",
             "operation-results/protocol.md", "operation-results/smoke.json")
    pins["hashes"].update({name: sha(baseline.FOLDER / name) for name in names})
    return pins


def replay(args):
    """Regrade #370's blocked patch separately after proving its original tree identity."""
    old = read_json(PRIOR / "results.json")[-1]
    if old["slot"] != "2-source" or old["checks"]["control.authority"]["kind"] != "setup":
        raise ValueError("Expected the blocked #370 slot")
    delta = PRIOR / "submissions/2-source.patch"
    output = args.root / "replay"
    with TemporaryDirectory() as scratch:
        original = Path(scratch) / "original"
        shutil.copytree(args.prior / "starter", original)
        site.apply(original, delta)
        if baseline.tool_digest(original) != old["tree"]:
            raise ValueError("Patch does not reconstruct the frozen submission")
    app = output / "upgraded"
    shutil.copytree(args.root / "starter", app)
    site.apply(app, delta)
    baseline.grade(app, args.archive, args.previous, output / "grades", None)
    checks = {p.stem: read_json(p)["kind"] for p in sorted((output / "grades").glob("*.json"))}
    result = dict(original=old["tree"], publicPatch=sha(delta), updated=baseline.tool_digest(app), checks=checks)
    if checks["control.authority"] not in ("setup", "build"):
        result["secondWarehouse"] = site.other_warehouse(
            app, args.archive, args.previous, output / "other", recheck_first=True)
    dump(output / "result.json", result)


def main():
    """Qualify and pin the SDK first, then freeze independent turns and grade them privately."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "gate", "pin", "start", "grade", "report", "replay"))
    for name in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--slot", choices=baseline.ORDER)
    args = parser.parse_args()
    if args.step == "stage":
        if not args.feed:
            parser.error("stage requires --feed")
        with inputs():
            baseline.stage(args.prior, args.feed, args.root)
        return
    if args.step == "gate":
        smoke = baseline.smoke(args.root)
        if smoke != read_json(site.DATA / "smoke.json"):
            raise ValueError("Development preflight changed")
        dump(DATA / "smoke.json", smoke)
        site.second_gate(args)
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        dump(path, pins)
        return
    if pins != read_json(path):
        raise ValueError("Pinned inputs changed")
    if args.step == "replay":
        replay(args)
        return
    if args.step == "report":
        args.destination = args.root / "reported"
        publish(args, pins, PRIOR)
        return
    with site.dispatch_prompt():
        if args.step == "start":
            asyncio.run(baseline.start(args.root, args.binary, pins))
        elif args.slot:
            site.grade(args, pins)
        else:
            parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
