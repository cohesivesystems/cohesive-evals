"""Repeat the #350 assignment using the published partition SDK and its matching CLI."""
import argparse
import asyncio
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, PROJECT, plant
from participant import files
from prepare import FOLDER
from repeat import ORDER, reconstruct, report, run, verify_original
from replay_sdk import FROZEN_RESULTS, upgraded_starter
from study import EXEC, cli_mounts
from trial import HERE, apply, qualification
from verify_pause import CHECKPOINT, CLEAN, checked, grade, tool_digest

DATA = FOLDER / "fresh"
SDK = read_json(FOLDER / "partitions/sdk.json")


def stage(original, feed, root):
    """Upgrade only release inputs, then plant the same six defects on the reference."""
    starter = upgraded_starter(original, feed, root, SDK)
    for case in ("reference", *DEFECTS):
        target = root / ("reference" if case == "reference" else f"controls/{case}/app")
        shutil.copytree(starter, target)
        apply(target, HERE / "reference.patch")
        if case in DEFECTS:
            plant(target / PROJECT, DEFECTS[case])


def check_starter(original, starter):
    """Require identical participant files except for dependencies and the refreshed export."""
    before = files(original)
    after = files(starter)
    for name in before.keys() | after.keys():
        if name.startswith("packages/") or name in {"dependency-manifest.json", "artifacts/development.json"}:
            continue
        if name.endswith("/packages.lock.json") and name in before and name in after:
            continue
        if name.endswith(".csproj") and name in before and name in after:
            expected = (original / name).read_bytes().replace(
                SDK["previous"].encode(), SDK["revision"][:8].encode())
            if (starter / name).read_bytes() == expected:
                continue
        if before.get(name) != after.get(name):
            raise ValueError(f"Unexpected starter change in {name}")


def preflight(args):
    """Fail before dispatch on drift in the prior campaign, SDK, budget or grading fixtures."""
    fixed = verify_original()
    checked(FOLDER / "results.json", FROZEN_RESULTS)
    old = read_json(FOLDER / "pins.json")
    if any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Assignment differs from #350")
    for name, digest in old["hashes"].items():
        checked(FOLDER / name, digest)
    if tool_digest(args.original / "starter") != old["starter"]:
        raise ValueError("Wrong #350 starter")
    check_starter(args.original / "starter", args.root / "starter")
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(args.previous) != CLEAN:
        raise ValueError("Pre-upgrade application changed")
    for place in ("starter", "cli"):
        checked(args.root / place / "dependency-manifest.json", SDK["manifest"])
    digest = tool_digest(args.root / "cli")
    cli_mounts("cohesive", args.root / "cli", digest)
    inputs = ("fresh_pause.py", "pins.json", "results.json", "replay_sdk.py", "partitions/sdk.json")
    evidence = qualification(args.root, args.previous)
    for name, control in evidence["controls"].items():
        original = old["qualification"]["controls"][name]
        if any(control[key] != original[key] for key in ("scenario", "assertion", "expected")):
            raise ValueError(f"Fault qualification changed for {name}")
    return dict(**fixed, hashes={name: sha(FOLDER / name) for name in inputs}, sdk=SDK,
                digest=digest, starter=tool_digest(args.root / "starter"),
                qualification=evidence)


def main():
    """Pin before launch and reuse the original isolated runner, grader and evidence schema."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["stage", "pin", "start", "grade", "report"])
    for key in ("root", "original", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--slot", choices=ORDER)
    args = parser.parse_args()
    if args.step == "stage":
        if not args.feed:
            parser.error("stage requires --feed")
        stage(args.original, args.feed, args.root)
        return
    pins = preflight(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError("Preserve the frozen assignment")
        dump(path, pins)
    elif pins != read_json(path):
        raise ValueError("Pinned inputs changed")
    elif args.step == "start":
        asyncio.run(run(args.root, args.binary, pins))
    elif args.step == "report":
        dump(DATA / "results.json", [report(args, slot, pins) for slot in ORDER])
    elif args.slot:
        output = args.root / "grades" / args.slot
        if output.exists():
            raise FileExistsError("Preserve the first grade")
        grade(reconstruct(args.root, args.slot, pins), args.archive, args.previous, output, None)
    else:
        parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
