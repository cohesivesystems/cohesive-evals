"""Repeat #373 with only the SDK, matched CLI and generated starter artifacts updated."""
import argparse
import asyncio
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import second_site as site
from second_site import baseline
from second_site_results import publish

DATA = baseline.FOLDER / "optional-reads"
PRIOR = baseline.FOLDER / "operation-results"
SDK = read_json(DATA / "sdk.json")


@contextmanager
def inputs():
    """Supply the sealed #373 starter to the registration runner with no source patch."""
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        (folder / "starter.patch").touch()
        for source in (baseline.DATA / "reference-host.patch", DATA / "smoke.json"):
            (folder / source.name).symlink_to(source)
        with patch.multiple(baseline, DATA=folder, ORIGINAL=PRIOR, SDK=SDK):
            yield


def assignment(args):
    """Require a qualified SDK-only change while preserving the prompt and every #373 gate."""
    with inputs():
        pins = baseline.assignment(args)
    old = read_json(PRIOR / "pins.json")
    if site.ticket() != old["prompt"] or pins["postgres"] != old["postgres"]:
        raise ValueError("Task or validation service changed")
    if SDK["previous"] != old["sdk"]["revision"][:8]:
        raise ValueError("Unexpected SDK parent")
    pins.update(prompt=site.ticket(), previousStarter=old["starter"], secondWarehouse=site.verify_gate(args.root))
    names = ("optional_trial.py", "second_site.py", "second_site_results.py", "repeat.py",
             "registration_results.py", "starter-guide/DEVELOPMENT.md", "operation-results/pins.json",
             "operation-results/results.json", "operation-results/observations.json",
             "second-site/requirement.md", "registration-trial/partition/required.patch",
             "registration-trial/submissions/1-cli.patch", "optional-reads/sdk.json",
             "optional-reads/protocol.md", "optional-reads/smoke.json")
    pins["hashes"].update({name: sha(baseline.FOLDER / name) for name in names})
    return pins


def main():
    """Gate dispatch on fixed inputs. Only start incurs model usage."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "gate", "pin", "start", "grade", "report"))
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
        if smoke != read_json(PRIOR / "smoke.json"):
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
