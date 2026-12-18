"""Run the #357 assignment with one additional business requirement and independent schedule."""
import argparse
import asyncio
from contextlib import contextmanager
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import registration_trial as baseline
from registration_results import other_warehouse
from trial import apply

DATA = baseline.FOLDER / "second-site"
PRIOR = baseline.DATA
SDK = read_json(DATA / "sdk.json")


@contextmanager
def inputs():
    """Supply the new files to the hash-pinned #357 runner without editing historical inputs."""
    # The runner expects these three files together. Only the marker fix replaces a starter edit.
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        for source in (PRIOR / "partition/starter.patch", PRIOR / "reference-host.patch", DATA / "smoke.json"):
            (folder / source.name).symlink_to(source)
        with patch.multiple(baseline, DATA=folder, ORIGINAL=PRIOR, SDK=SDK):
            yield


def second_gate(args):
    """Require a working second site and reject a buildable guard-only repair with no startup row."""
    root = args.root
    reference = other_warehouse(root / "reference", args.archive, args.previous, root / "other/reference", recheck_first=True)
    if reference["kind"] != "passed":
        raise ValueError(reference)
    negative = root / "guard-only"
    shutil.copytree(root / "starter", negative)
    apply(negative, PRIOR / "submissions/1-cli.patch")
    apply(negative, PRIOR / "partition/required.patch")
    other_warehouse(negative, args.archive, args.previous, root / "other/negative", recheck_first=True)
    verify_gate(root)


def verify_gate(root):
    """Keep the new check independent from the 27 historical scenarios and their controls."""
    reference = read_json(root / "other/reference/control.scope.json")
    negative = read_json(root / "other/negative/control.scope.json")
    if (reference["kind"] != "passed" or negative["kind"] != "behavioral"
            or negative["assertion"] != "other.pause" or negative["expected"] != [204, None]
            or negative["observed"][0] != 422):
        raise ValueError((reference, negative))
    return dict(reference=reference, guardOnly=negative, tree=baseline.tool_digest(root / "guard-only"))


def ticket():
    """Append only the second-site outcome to the original request before the unchanged budget notice."""
    task = (baseline.HERE / "task.md").read_text().rstrip()
    return baseline.CALIBRATION.prompt(task + "\n\n" + (DATA / "requirement.md").read_text())


def assignment(args):
    """Verify old and new checks, toolchain, guide, task and meter before every dispatch or grade."""
    with inputs():
        pins = baseline.assignment(args)
    # The inherited hashes describe the old runner. Pin the new overlay separately.
    pins["secondWarehouse"] = verify_gate(args.root)
    pins["prompt"] = ticket()
    names = ("second_site.py", "registration_results.py", "repeat.py", "second-site/requirement.md",
             "second-site/sdk.json", "second-site/protocol.md", "second-site/smoke.json",
             "registration-trial/partition/starter.patch", "registration-trial/partition/required.patch",
             "registration-trial/pins.json", "registration-trial/results.json",
             "registration-trial/submissions/1-cli.patch")
    pins["hashes"].update({name: sha(baseline.FOLDER / name) for name in names})
    return pins


def grade(args, pins):
    """Grade the original schedules once, then exercise a separate fresh second site if runnable."""
    root, slot = args.root, args.slot
    work = baseline.reconstruct(root, slot, pins)
    output = root / "grades" / slot
    if output.exists():
        raise FileExistsError(output)
    baseline.grade(work, args.archive, args.previous, output, None)
    first = read_json(output / "control.authority.json")
    if first["kind"] not in ("build", "setup"):
        other_warehouse(work, args.archive, args.previous, root / "other" / slot, recheck_first=True)


def main():
    """Require a committed assignment and fresh output directories for the four authorized turns."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "gate", "pin", "start", "grade"))
    for key in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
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
        probe = baseline.smoke(args.root)
        if (DATA / "smoke.json").exists() and probe != read_json(DATA / "smoke.json"):
            raise ValueError("Preflight smoke result changed")
        dump(DATA / "smoke.json", probe)
        second_gate(args)
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        dump(path, pins)
        return
    if pins != read_json(path):
        raise ValueError("Assignment changed")
    with dispatch_prompt():
        if args.step == "start":
            asyncio.run(baseline.start(args.root, args.binary, pins))
        elif args.slot:
            grade(args, pins)
        else:
            parser.error("grade requires --slot")


@contextmanager
def dispatch_prompt():
    """Pair the historical runner and its dispatch verifier with the same revised prompt."""
    with patch.object(baseline, "ticket", ticket), patch("repeat.ticket", ticket):
        yield


if __name__ == "__main__":
    main()
