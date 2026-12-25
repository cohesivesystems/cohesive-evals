"""Stage and qualify #353's starter with service preflight in the ordinary development export."""
import argparse
import asyncio
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, PROJECT, plant
from discover_check import DATA as PRIOR, SDK, screen
from prepare import FOLDER, refresh
from repeat import ORDER, reconstruct, report, run, verify_original
from study import EXEC, cli_mounts
from trial import HERE, apply, qualification
from verify_pause import CHECKPOINT, CLEAN, checked, grade, tool_digest

DATA = FOLDER / "export-preflight"


def stage(prior, root):
    """Apply one treatment to the exact previous starter and regenerate the mounted snapshot."""
    pins = read_json(PRIOR / "pins.json")
    for name, digest in (("starter", pins["starter"]), ("cli", pins["digest"])):
        if tool_digest(prior / name) != digest:
            raise ValueError(f"Wrong #353 {name}")
        shutil.copytree(prior / name, root / name)
    starter = root / "starter"
    apply(starter, DATA / "starter.patch")
    refresh(starter, root / "cli")
    for case in ("reference", *DEFECTS):
        app = root / ("reference" if case == "reference" else f"controls/{case}/app")
        shutil.copytree(starter, app)
        apply(app, HERE / "reference.patch")
        if case in DEFECTS:
            plant(app / PROJECT, DEFECTS[case])


def assignment(args):
    """Check the shared SDK, fixtures, fault signatures and the exact treatment before dispatch."""
    from tempfile import TemporaryDirectory
    from participant import files

    fixed = verify_original()
    old = read_json(PRIOR / "pins.json")
    if old["sdk"] != SDK or any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Treatment changed more than the export")
    for name, digest in old["hashes"].items():
        checked(FOLDER / name, digest)
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(args.previous) != CLEAN or tool_digest(args.prior / "starter") != old["starter"]:
        raise ValueError("Application checkpoint drift")
    cli_mounts("cohesive", args.root / "cli", old["digest"])
    starter = args.root / "starter"
    with TemporaryDirectory() as temp:
        copy = Path(temp) / "expected"
        shutil.copytree(args.prior / "starter", copy)
        apply(copy, DATA / "starter.patch")
        before, after = files(copy), files(starter)
        changes = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
        if changes != {"artifacts/development.json"} or "artifacts/development.json" not in after:
            raise ValueError(f"Unexpected differences from the patched starter: {changes}")
    evidence = qualification(args.root, args.previous)
    for name, fault in evidence["controls"].items():
        original = old["qualification"]["controls"][name]
        if any(fault[key] != original[key] for key in ("scenario", "assertion", "expected")):
            raise ValueError(f"Fault changed for {name}")
    inputs = ("export_trial.py", "qualify_export.py", "check-discovery/pins.json", "check-discovery/results.json",
              "export-preflight/protocol.md", "export-preflight/starter.patch", "export-preflight/controls.json")
    return dict(**fixed, hashes={k: sha(FOLDER / k) for k in inputs}, sdk=SDK,
                digest=old["digest"], starter=tool_digest(starter), qualification=evidence)


def publish(args, pins):
    """Reconcile first grades and record observable export results separately from CLI attempts."""
    from measure import metrics

    rows = []
    for slot in ORDER:
        row = report(args, slot, pins)
        frozen = args.root / "frozen" / slot
        row["signals"] = screen(frozen, row["trace"])
        items = []
        metrics(frozen, observe_command=items.append)
        # A shell invocation can contain several commands, so shell exit alone cannot prove an export.
        row["preflight"] = [
            dict(command=i, reports=(item.get("aggregatedOutput") or "").count("cohesive.check/v1 "))
            for i, item in enumerate(items, 1)
            if "cohesive.check/v1 " in (item.get("aggregatedOutput") or "")
        ]
        rows.append(row)
    dump(DATA / "results.json", rows)


def main():
    """Preserve the original run and grade paths. Only start launches new author sessions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "pin", "start", "grade", "report"))
    for key in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--slot", choices=ORDER)
    args = parser.parse_args()
    if args.step == "stage":
        stage(args.prior, args.root)
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        dump(path, pins)
    elif pins != read_json(path):
        raise ValueError("Pinned assignment changed")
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
