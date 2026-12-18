"""Repeat the warehouse maintenance task with a newer SDK and the original optional CLI assignment."""
import argparse
import asyncio
from pathlib import Path
import re
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, PROJECT, plant
from measure import COMMAND, metrics
from participant import files
from prepare import FOLDER
from repeat import ORDER, reconstruct, report, run, verify_original
from replay_sdk import upgraded_starter
from study import EXEC, cli_mounts
from trial import HERE, apply, qualification
from verify_pause import CHECKPOINT, CLEAN, checked, grade, tool_digest

DATA = FOLDER / "check-discovery"
PRIOR = FOLDER / "fresh"
SDK = read_json(PRIOR / "check/sdk.json")


def stage(original, feed, root):
    """Upgrade the common #350 starter directly to the released check SDK. No preflight hints."""
    base = read_json(FOLDER / "sdk.json")
    starter = upgraded_starter(original, feed, root, dict(SDK, previous=base["revision"][:8]))
    for case in ("reference", *DEFECTS):
        app = root / ("reference" if case == "reference" else f"controls/{case}/app")
        shutil.copytree(starter, app)
        apply(app, HERE / "reference.patch")
        if case in DEFECTS:
            plant(app / PROJECT, DEFECTS[case])


def verify_starter(prior, starter, previous):
    """Compare all participant files with #352 except packages, locks and the regenerated export."""
    before, after = files(prior), files(starter)
    for name in before.keys() | after.keys():
        if name.startswith("packages/") or name in {"dependency-manifest.json", "artifacts/development.json"}:
            continue
        if name not in before or name not in after:
            raise ValueError(f"Changed starter inventory at {name}")
        if name.endswith("/packages.lock.json"):
            continue
        if name.endswith(".csproj"):
            old = (prior / name).read_bytes()
            if old.replace(previous.encode(), SDK["revision"][:8].encode()) == (starter / name).read_bytes():
                continue
        if before[name] != after[name]:
            raise ValueError(f"Changed participant file {name}")


def assignment(args):
    """Reject drift in the previous experiment or any fixture before authoring and grading."""
    fixed = verify_original()
    old = read_json(PRIOR / "pins.json")
    if any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Assignment differs from #352")
    for name, digest in old["hashes"].items():
        checked(FOLDER / name, digest)
    if tool_digest(args.prior / "starter") != old["starter"]:
        raise ValueError("Expected #352 starter")
    root = args.root
    verify_starter(args.prior / "starter", root / "starter", old["sdk"]["revision"][:8])
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(args.previous) != CLEAN:
        raise ValueError("Previous application changed")
    for place in ("starter", "cli"):
        manifest = checked(root / place / "dependency-manifest.json", SDK["manifest"])
        if read_json(manifest)["sourceRevision"] != SDK["revision"]:
            raise ValueError("SDK revision mismatch")
    digest = tool_digest(root / "cli")
    cli_mounts("cohesive", root / "cli", digest)
    evidence = qualification(root, args.previous)
    for name, fault in evidence["controls"].items():
        original = old["qualification"]["controls"][name]
        if any(fault[key] != original[key] for key in ("scenario", "assertion", "expected")):
            raise ValueError(f"Control changed for {name}")
    inputs = ("discover_check.py", "fresh/pins.json", "fresh/results.json", "fresh/check/sdk.json",
              "check-discovery/protocol.md")
    return dict(**fixed, hashes={path: sha(FOLDER / path) for path in inputs}, sdk=SDK,
                digest=digest, starter=tool_digest(root / "starter"), qualification=evidence)


# Treat matches as leads. Confirm actual calls, help text and follow-up edits in the trace.
PREFLIGHT = re.compile(
    r"cohesive\s+check\b|declared preflight checks|check\.(unsupported|build|protocol)|"
    r"RunPreflightAsync|CohesiveCheck|ValidatePartitionRowAsync|partitionRowMissing|unreachableRejection",
    re.IGNORECASE,
)


def screen(folder, trace):
    """Locate relevant commands in one private trace without publishing commands or terminal output."""
    signals = dict(cli=[], search=[], visible=[], missing=[])
    count = 0

    def observe(item):
        """Use completed command ordinals, matching the original shell measurements."""
        nonlocal count
        count += 1
        command = item["command"]
        if "check" in COMMAND.findall(command):
            signals["cli"].append(count)
        elif PREFLIGHT.search(command):
            signals["search"].append(count)
        output = item.get("aggregatedOutput")
        if output is None:
            signals["missing"].append(count)
        elif PREFLIGHT.search(output):
            signals["visible"].append(count)

    if metrics(folder, observe_command=observe)["trace"] != trace:
        raise ValueError("Trace differs from the frozen result")
    return signals


def publish(args, pins):
    """Keep the original score format and inspect both campaigns with the same command screen."""
    rows = [report(args, slot, pins) for slot in ORDER]
    leads = {}
    for name, root, scores in (("352", args.prior, read_json(PRIOR / "results.json")), ("repeat", args.root, rows)):
        leads[name] = {row["slot"]: screen(root / "frozen" / row["slot"], row["trace"]) for row in scores}
    dump(DATA / "results.json", rows)
    dump(DATA / "signals.json", leads)


def main():
    """Pin inputs once. Only start dispatches paid turns. Grades always use frozen submissions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "pin", "start", "grade", "report"))
    for key in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--slot", choices=ORDER)
    parser.add_argument("--original", type=Path, help="Common #350 starter folder for staging")
    parser.add_argument("--feed", type=Path)
    args = parser.parse_args()
    if args.step == "stage":
        if not args.original or not args.feed:
            parser.error("stage requires --original and --feed")
        stage(args.original, args.feed, args.root)
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        dump(path, pins)
    elif pins != read_json(path):
        raise ValueError("Pinned inputs changed")
    elif args.step == "start":
        asyncio.run(run(args.root, args.binary, pins))
    elif args.step == "report":
        publish(args, pins)
    elif args.slot:
        output = args.root / "grades" / args.slot
        if output.exists():
            raise FileExistsError(output)
        grade(reconstruct(args.root, args.slot, pins), args.archive, args.previous, output, None)
    else:
        parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
