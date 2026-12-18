"""Repeat #339 in its original order, replacing only the SDK, reader and exporter dependency."""
import argparse
import asyncio
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.evidence import dump, read_json, sha
from participant import files
from prepare import FOLDER, SDK
from study import CALIBRATION, EXEC, IMAGE, MODEL, SECONDS, author, cli_mounts
from trial import HERE, ORDER, PROTECTED, apply, observations, qualification, ticket
from verify_pause import CHECKPOINT, CLEAN, checked, grade, panel, tool_digest

PINS = FOLDER / "pins.json"


def verify_original():
    """Refuse changes to the original reader experiment, including its prompt and grading code."""
    old = read_json(HERE / "pins.json")
    for name, digest in old["hashes"].items():
        checked(HERE / name, digest)
    version = subprocess.check_output(["codex", "--version"], text=True).strip()
    fixed = dict(model=MODEL, budget=CALIBRATION.limit, seconds=SECONDS, image=IMAGE, controller=version,
                 binary=EXEC, order=list(ORDER), checkpoint=CHECKPOINT)
    if any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Controller or assignment differs from #339")
    return fixed


def preflight(args):
    """Check both release inputs, retain the pre-upgrade binary and require live qualification."""
    fixed = verify_original()
    root = args.root
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(args.previous) != CLEAN:
        raise ValueError("Pre-upgrade application changed")
    for place in ("starter", "cli"):
        checked(root / place / "dependency-manifest.json", SDK["manifest"])
    evidence = qualification(root, args.previous)
    digest = tool_digest(root / "cli")
    cli_mounts("cohesive", root / "cli", digest)
    inputs = ("prepare.py", "repeat.py", "sdk.json", "exporter.patch", "setup.json",
              "../pins.json", "../results.json", "../../../../participant-grants/stage_sdk.py")
    return dict(**fixed, hashes={p: sha(FOLDER / p) for p in inputs}, sdk=SDK, digest=digest,
                starter=tool_digest(root / "starter"), qualification=evidence)


def reader(slot, pins):
    """Return a verified reader identity only for the middle two author sessions."""
    if slot not in ORDER:
        raise ValueError("Unknown assignment")
    return pins["digest"] if slot.endswith("-cli") else ""


async def run(root, binary, pins):
    """Launch fresh isolated turns without retries or visible grading feedback."""
    (root / "sessions").mkdir()
    for slot in ORDER:
        digest = reader(slot, pins)
        mounts = cli_mounts("cohesive", root / "cli", digest) if digest else []
        if tool_digest(root / "starter") != pins["starter"]:
            raise ValueError("Starter changed between turns")
        await author(root, binary, slot, root / "starter", ticket(), mounts, reader=digest)


def reconstruct(root, slot, pins):
    """Verify dispatch and reconstruct frozen changes before passing them to the original grader."""
    starter = root / "starter"
    before = files(starter)
    frozen = root / "frozen" / slot
    expected = dict(source=before, prompt=ticket(), model=MODEL, image=IMAGE, reader=reader(slot, pins))
    if read_json(frozen / "dispatch.json") != expected:
        raise ValueError(f"Unexpected dispatch for {slot}")
    candidate = root / "candidates" / slot
    if not candidate.exists():
        shutil.copytree(starter, candidate)
        apply(candidate, frozen / "submission.patch")
    after = files(candidate)
    recorded = files(root / "sessions" / slot / "work")
    excluded = {"bin", "obj", "__pycache__"}
    if after != {p: h for p, h in recorded.items() if excluded.isdisjoint(Path(p).parts)}:
        raise ValueError(f"Submission mismatch for {slot}")
    for name in before.keys() | after.keys():
        if name in PROTECTED or name.startswith("packages/") or name.endswith("packages.lock.json"):
            if before.get(name) != after.get(name):
                raise ValueError(f"Protected input changed in {slot}: {name}")
    return candidate


def report(args, slot, pins):
    """Keep measured outcomes distinct from prerequisites the application never reached."""
    root = args.root
    work = reconstruct(root, slot, pins)
    checks = {}
    blocked = None
    for name in panel(args.previous):
        path = root / "grades" / slot / (name + ".json")
        if blocked:
            if path.exists():
                raise ValueError(f"Unexpected grade after {blocked}")
            checks[name] = dict(kind="blocked", prerequisite=blocked)
            continue
        result = read_json(path)
        if result["kind"] == "build" or (name == "control.authority" and result["kind"] == "setup"):
            blocked = name
        allowed = ("kind", "assertion", "status", "overlap", "barrier")
        checks[name] = {k: result[k] for k in allowed if k in result}
    metrics = observations(root / "frozen" / slot, root / "starter", work)
    return dict(slot=slot, reader=bool(reader(slot, pins)), checks=checks, **metrics)


def main():
    """Keep paid dispatch opt-in and enforce the same pins for each independent grading step."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["pin", "start", "grade", "report"])
    for key in ("root", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--slot", choices=ORDER)
    args = parser.parse_args()
    pins = preflight(args)
    if args.step == "pin":
        if PINS.exists():
            raise FileExistsError("Preserve the existing assignment")
        dump(PINS, pins)
    elif pins != read_json(PINS):
        raise ValueError("Pinned inputs changed")
    elif args.step == "start":
        asyncio.run(run(args.root, args.binary, pins))
    elif args.step == "report":
        dump(FOLDER / "results.json", [report(args, slot, pins) for slot in ORDER])
    elif args.slot:
        grade(reconstruct(args.root, args.slot, pins), args.archive, args.previous,
              args.root / "grades" / args.slot, None)
    else:
        parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
