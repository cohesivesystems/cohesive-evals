"""Pin, dispatch and reconstruct the counterbalanced warehouse maintenance comparison."""
import argparse
import asyncio
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, caught, stage
from measure import metrics
from participant import files
from study import CALIBRATION, CLI, EXEC, IMAGE, MODEL, SECONDS, author, cli_mounts
from verify_pause import CHECKPOINT, CLEAN, HERE, checked, grade, panel, tool_digest
from warehouse_replay import apply

ORDER = ("1-source", "1-cli", "2-cli", "2-source")
BASE = read_json(HERE.parent / "discovery/pins.json")
PROTECTED = ("src/Fulfillment.Application/FixtureAuthentication.cs", "Directory.Build.props",
             "global.json", "NuGet.config", "dependency-manifest.json")


def ticket():
    """Supply the identical business request and budget with no command hints."""
    return CALIBRATION.prompt((HERE / "task.md").read_text())


def assignment(slot):
    """Record actual CLI access as a digest, with an empty value for the unmounted arm."""
    if slot not in ORDER:
        raise ValueError("Unknown assignment")
    return CLI if slot.endswith("-cli") else ""


def qualification(root, previous):
    """Require every independent scenario and named fault before allowing paid sessions."""
    fields = ("kind", "overlap", "status", "commits", "outage", "migrations", "revision")
    reference = {}
    for name in panel(previous):
        result = read_json(root / "qualified" / (name + ".json"))
        if result["kind"] != "passed":
            raise ValueError(f"Reference failed {name}")
        reference[name] = {k: v for k, v in result.items() if k in fields}
    controls = {}
    for name, fault in DEFECTS.items():
        result = read_json(root / "controls" / name / "grades" / (fault.case + ".json"))
        if not caught(result, fault):
            raise ValueError(f"Control missed {name}")
        controls[name] = dict(scenario=fault.case, assertion=result["assertion"],
                              expected=result["expected"], observed=result["observed"],
                              tree=tool_digest(root / "controls" / name / "app"))
    return dict(tree=tool_digest(root / "reference"), reference=reference, controls=controls)


def verify_builds(args):
    """Recreate the exact positive and negative controls once, before publishing their digests."""
    builds = [(args.root / "reference", None)]
    builds.extend((args.root / "controls" / name / "app", fault) for name, fault in DEFECTS.items())
    for tree, fault in builds:
        with TemporaryDirectory() as scratch:
            work = Path(scratch) / "app"
            stage(args.previous, work, fault)
            if tool_digest(work) != tool_digest(tree):
                raise ValueError(f"Stale control tree {tree}")


def preflight(args):
    """Bind starter, controller, assessment rules and reference evidence to the published pins."""
    source = args.base / "inputs/2"
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    cli_mounts("cohesive", args.base / "cli", CLI)
    version = subprocess.check_output(["codex", "--version"], text=True).strip()
    expected = dict(model=MODEL, budget=CALIBRATION.limit, seconds=SECONDS, image=IMAGE,
                    digest=CLI, controller=version, binary=EXEC)
    if any(BASE[k] != value for k, value in expected.items()):
        raise ValueError("Controller or tool drift")
    if tool_digest(source) != BASE["cases"]["2"]["tree"] or tool_digest(args.previous) != CLEAN:
        raise ValueError("Expected the unannotated clean #334 starter")
    if any(word in ticket().lower() for word in ("cohesive", "mcp", "explain --")):
        raise ValueError("Tool hint in author packet")
    paths = ("task.md", "protocol.md", "verify_pause.py", "controls.py", "reference.patch", "trial.py",
             "../discovery/study.py", "../discovery/measure.py", "../../../verify_approval.py", "../../../../partner-access/verify_access.py",
             "../../../../warehouse-membership/verify_membership.py", "../../../../driver/grade_release.py")
    return dict(**expected, order=list(ORDER), starter=BASE["cases"]["2"], checkpoint=CHECKPOINT,
                hashes={name: sha(HERE / name) for name in paths},
                qualification=qualification(args.root, args.previous))


async def start(args):
    """Launch four independent turns in order. Never replace a failed or truncated author."""
    if preflight(args) != read_json(HERE / "pins.json"):
        raise ValueError("Inputs differ from reviewed pins")
    (args.root / "sessions").mkdir()
    for slot in ORDER:
        reader = assignment(slot)
        mounts = cli_mounts("cohesive", args.base / "cli", CLI) if reader else []
        await author(args.root, args.binary, slot, args.base / "inputs/2", ticket(), mounts, reader=reader)


def candidate(args, slot):
    """Recover the exact author delta on the pinned starter and reject protected fixture or package drift."""
    frozen = args.root / "frozen" / slot
    starter = args.base / "inputs/2"
    before = files(starter)
    expected = dict(source=before, prompt=ticket(), model=MODEL, image=IMAGE, reader=assignment(slot))
    if read_json(frozen / "dispatch.json") != expected:
        raise ValueError("Unexpected dispatch")
    work = args.root / "candidates" / slot
    if not work.exists():
        shutil.copytree(starter, work)
        apply(work, frozen / "submission.patch")
    after = files(work)
    submitted = {p: v for p, v in files(args.root / "sessions" / slot / "work").items()
                 if not {"bin", "obj", "__pycache__"}.intersection(Path(p).parts)}
    if after != submitted:
        raise ValueError(f"Submission reconstruction mismatch in {slot}")
    for name in before.keys() | after.keys():
        if name in PROTECTED or name.startswith("packages/") or name.endswith("packages.lock.json"):
            if before.get(name) != after.get(name):
                raise ValueError(f"Protected file changed in {slot}: {name}")
    return work


def source_lines(starter):
    """Index distinctive full lines of starter code, excluding comments and cross-file repeats."""
    owners = defaultdict(set)
    for path in (starter / "src").rglob("*.cs"):
        for line in path.read_text().splitlines():
            text = line.strip()
            if len(text) >= 32 and not text.startswith("//"):
                owners[text].add(path.relative_to(starter).as_posix())
    return {line: next(iter(paths)) for line, paths in owners.items() if len(paths) == 1}


def observations(folder, starter, work):
    """Reconcile metering and measure visible source evidence without publishing raw shell activity."""
    index = source_lines(starter)
    seen = set()
    size = missing = 0

    def count(item):
        """Only count bytes the shell recorded. An absent response is not a measured empty string."""
        nonlocal size, missing
        output = item.get("aggregatedOutput")
        if output is None:
            missing += 1
            return
        size += len(output.encode())
        seen.update(index[line.strip()] for line in output.splitlines() if line.strip() in index)

    usage = metrics(folder, extended=True, observe_command=count)
    before, after = files(starter), files(work)
    edits = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    return dict(**usage, shellBytes=size, missingOutputs=missing, visibleSource=sorted(seen), changed=edits,
                tree=tool_digest(work), patch=sha(folder / "submission.patch"), dispatch=sha(folder / "dispatch.json"))


def results(args, slot):
    """Publish classifications only. Do not infer a pass for an unexecuted or blocked check."""
    work = candidate(args, slot)
    folder = args.root / "frozen" / slot
    observations_by_case = {}
    stop = None
    for name in panel(args.previous):
        path = args.root / "grades" / slot / (name + ".json")
        if not path.exists():
            if not stop:
                raise ValueError(f"Missing result {slot}/{name}")
            observations_by_case[name] = dict(kind="blocked", prerequisite=stop)
            continue
        result = read_json(path)
        if result["kind"] in ("setup", "build"):
            stop = name
        fields = ("kind", "assertion", "status", "overlap", "barrier")
        observations_by_case[name] = {k: result[k] for k in fields if k in result}
    return dict(slot=slot, reader=bool(assignment(slot)), checks=observations_by_case,
                **observations(folder, args.base / "inputs/2", work))


def main():
    """Keep paid dispatch separate from replay and explicitly select any diagnostic reruns."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["pin", "start", "grade", "report"])
    for name in ("root", "base", "archive", "previous", "binary"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    parser.add_argument("--slot", choices=ORDER)
    parser.add_argument("--checks", nargs="+")
    args = parser.parse_args()
    if args.step == "pin":
        verify_builds(args)
        dump(HERE / "pins.json", preflight(args))
    elif args.step == "start":
        asyncio.run(start(args))
    elif args.slot or args.step == "report":
        if preflight(args) != read_json(HERE / "pins.json"):
            raise ValueError("Grading environment changed")
        if args.step == "report":
            dump(HERE / "results.json", [results(args, slot) for slot in ORDER])
        else:
            grade(candidate(args, args.slot), args.archive, args.previous, args.root / "grades" / args.slot, args.checks)
    else:
        parser.error("grade needs --slot")


if __name__ == "__main__":
    main()
