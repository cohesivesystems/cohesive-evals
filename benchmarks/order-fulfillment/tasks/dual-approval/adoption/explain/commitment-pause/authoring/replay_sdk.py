"""Replay frozen #350 applications on the pinned required-read and partition SDKs."""
import argparse
import fcntl
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, PROJECT, plant
from mounts import extract_tool
from participant import files
from prepare import FOLDER, qualify, refresh
from sdk_release import relock
from stage_sdk import change_sdk
from trial import HERE, apply, qualification
from verify_pause import CLEAN, checked, grade, panel, tool_digest

DATA = FOLDER / "replay"
FROZEN_RESULTS = "dffb027bf5356ae55894d61e0e09f277f71298c275c899d73dd01c323cb22750"
CASES = ("1-cli", "2-source", "2-cli", "2-cli-explicit")
DIAGNOSTICS = {
    "1-cli-split": ("1-cli", ["split"]),
    "1-cli-ready": ("1-cli", ["split", "1-cli-seed"]),
    "2-source-ready": ("2-source", ["2-source-seed"]),
    "1-cli-site": ("1-cli", ["split", "1-cli-seed", "1-cli-site"]),
    "2-source-site": ("2-source", ["2-source-seed", "2-source-site"]),
}
TARGETED = {
    "2-cli": ("pause.approve", "pause.order.approve"),
    "1-cli-split": ("control.authority",),
    "1-cli-site": ("control.scope",),
    "2-source-site": ("control.scope",),
}


def upgraded_starter(original, feed, root, sdk):
    """Verify frozen inputs and rebuild the offline starter and CLI on a published pin."""
    pins = read_json(FOLDER / "pins.json")
    for folder in (HERE, FOLDER):
        for name, digest in read_json(folder / "pins.json")["hashes"].items():
            checked(folder / name, digest)
    if tool_digest(original / "starter") != pins["starter"] or tool_digest(original / "cli") != pins["digest"]:
        raise ValueError("Wrong #350 starter or CLI")
    checked(FOLDER / "results.json", FROZEN_RESULTS)
    rows = {row["slot"]: row for row in read_json(FOLDER / "results.json")}
    for slot, row in rows.items():
        if tool_digest(original / "archived" / slot) != row["tree"]:
            raise ValueError(f"Frozen tree changed in {slot}")

    starter = root / "starter"
    shutil.copytree(original / "starter", starter)
    change_sdk(starter, feed, sdk)
    project = starter / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(sdk["previous"], sdk["revision"][:8]))
    relock(starter, "Development")
    cli = root / "cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    shutil.copy(original / "cli/cohesive", cli)
    for target in (starter, cli):
        shutil.copyfile(feed / "dependency-manifest.json", target / "dependency-manifest.json")
    refresh(starter, cli)
    return starter


def stage(original, feed, root):
    """Stage required-read replays and fault controls on their original SDK pin."""
    starter = upgraded_starter(original, feed, root, read_json(DATA / "sdk.json"))

    for case in CASES:
        slot = case.removesuffix("-explicit")
        changes = [DATA / "explicit.patch"] if case != slot else []
        stage_copy(starter, root / "copies" / case, original / "archived" / slot, changes)
    for case in ("reference", *DEFECTS):
        target = root / ("reference" if case == "reference" else f"controls/{case}/app")
        copy_starter(starter, target)
        apply(target, HERE / "reference.patch")
        if case in DEFECTS:
            plant(target / PROJECT, DEFECTS[case])
    dump(root / "trees.json", {case: tool_digest(root / "copies" / case) for case in CASES})


def copy_starter(starter, target):
    """Copy the application without the stale reader snapshot. HTTP grading uses source."""
    shutil.copytree(starter, target)
    (target / "artifacts/development.json").unlink()


def stage_copy(starter, target, original, changes):
    """Reconstruct the archived C# before layering any unscored diagnostic changes."""
    copy_starter(starter, target)
    apply(target, FOLDER / "submissions" / (original.name + ".patch"))
    if sources(target) != sources(original):
        raise ValueError(f"Source drift in {original.name}")
    for patch in changes:
        apply(target, patch)


def sources(tree):
    """Return hashes of application, test and exporter code independent of SDK lockfiles."""
    return {path: digest for path, digest in files(tree).items() if path.endswith(".cs")}


def diagnostics(root):
    """Stage isolated registration, migration and warehouse setup diagnostics."""
    trees = read_json(root / "trees.json")
    for name, (slot, patches) in DIAGNOSTICS.items():
        source = root / "copies" / slot
        if tool_digest(source) != trees[slot]:
            raise ValueError(f"Changed SDK replay in {slot}")
        target = root / "copies" / name
        shutil.copytree(source, target)
        for patch in patches:
            apply(target, DATA / (patch + ".patch"))
        trees[name] = tool_digest(target)
    dump(root / "trees.json", trees)


def connection_failure(result):
    """Recognize fixture connection errors without treating a failed assertion as retryable."""
    return result.get("kind") == "setup" and result.get("detail") == "ConnectionError"


def search_failures(folder):
    """Select only connection failures, never behavioral, unsupported or build outcomes."""
    selected = {}
    for path in sorted(folder.glob("*.json")):
        result = read_json(path)
        if connection_failure(result):
            selected[path.stem] = result
    return selected


def retry_search(root, archive, previous):
    """Reopen each affected application with a fresh search fixture and retain the first observations."""
    for case in (*CASES, *DIAGNOSTICS):
        failures = search_failures(root / "grades" / case)
        if failures:
            # These are the only two checks with a verified lost Elasticsearch fixture.
            if case != "2-source-ready" or not failures.keys() <= {"inherited", "reservation"}:
                raise ValueError(f"Unexpected setup failure in {case}. Investigate before retrying.")
            target = root / "retried" / case
            if target.exists():
                raise FileExistsError(target)
            grade(root / "copies" / case, archive, previous, target, list(failures))


def summarize(folder, names, retried=None):
    """Keep observed failures separate from cases blocked by a failed prerequisite."""
    checks = {}
    blocked = None
    for name in names:
        path = folder / (name + ".json")
        if blocked:
            if path.exists():
                raise ValueError(f"Unexpected result after {blocked}")
            checks[name] = dict(kind="blocked", prerequisite=blocked)
            continue
        result = read_json(path)
        if retried is not None and (retried / path.name).exists():
            if not connection_failure(result):
                raise ValueError(f"Cannot replace an observed behavior for {name}")
            result = read_json(retried / path.name)
        fields = ("kind", "assertion", "status", "overlap", "barrier", "commits",
                  "outage", "migrations", "revision", "detail")
        checks[name] = {key: result[key] for key in fields if key in result}
        if result["kind"] == "behavioral":
            for key in ("expected", "observed"):
                checks[name][key] = result[key]
        if result["kind"] == "build" or (name == "control.authority" and result["kind"] == "setup"):
            blocked = name
    return checks


def report(root, previous):
    """Require a qualified reference and record only the checks run on each replay."""
    checked(FOLDER / "results.json", FROZEN_RESULTS)
    evidence = qualification(root, previous)
    evidence["frozenResults"] = FROZEN_RESULTS
    evidence["sdk"] = read_json(DATA / "sdk.json")["revision"]
    evidence["patches"] = {p.name: sha(p) for p in sorted(DATA.glob("*.patch"))}
    evidence["copies"] = {}
    for case in (*CASES, *DIAGNOSTICS):
        names = TARGETED.get(case) or panel(previous)
        evidence["copies"][case] = dict(
            tree=tool_digest(root / "copies" / case),
            checks=summarize(root / "grades" / case, names, root / "retried" / case))
        first = search_failures(root / "grades" / case)
        if first:
            evidence["copies"][case]["initialSetup"] = first
    return evidence


def partitions(args):
    """Replay the two required-read submissions with typed, per-host initial policy rows."""
    folder = FOLDER / "partitions"
    sdk = read_json(folder / "sdk.json")
    root = args.root
    starter = upgraded_starter(args.original, args.feed, root, sdk)
    patches = {"1-cli": [DATA / "split.patch", folder / "1-cli.patch"],
               "2-source": [folder / "2-source.patch"]}
    evidence = dict(sdk=sdk["revision"], frozenResults=FROZEN_RESULTS, copies={})
    for slot, changes in patches.items():
        # Only the CLI copy needs the previous split between 202 and 204 response groups.
        target = root / "copies" / slot
        original = args.original / "archived" / slot
        stage_copy(starter, target, original, changes)
        digest = tool_digest(target)
        output = root / "grades" / slot
        print(slot, digest, flush=True)
        grade(target, args.archive, args.previous, output, None)
        if tool_digest(target) != digest:
            raise ValueError(f"Replay changed during grading in {slot}")
        evidence["copies"][slot] = dict(
            original=tool_digest(original), tree=digest,
            changes={p.name: sha(p) for p in changes},
            checks=summarize(output, panel(args.previous)))
    dump(root / "results.json", evidence)


def main():
    """Run one isolated replay phase without launching an author or updating frozen grades."""
    parser = argparse.ArgumentParser(description=__doc__)
    cases = (*CASES, *DIAGNOSTICS)
    phases = ["partitions", "stage", "reference", "controls", "diagnostics", *cases, "retry-search", "report"]
    parser.add_argument("step", choices=phases)
    for name in ("root", "original", "feed", "archive", "previous"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    if tool_digest(args.previous) != CLEAN:
        raise ValueError("Changed pre-upgrade application")
    root = args.root
    if args.step in cases or args.step in ("report", "retry-search"):
        trees = read_json(root / "trees.json")
        selected = (args.step,) if args.step in cases else cases
        for case in selected:
            if tool_digest(root / "copies" / case) != trees[case]:
                raise ValueError(f"Replay changed after staging in {case}")
    if args.step == "partitions":
        partitions(args)
    elif args.step == "stage":
        stage(args.original, args.feed, root)
    elif args.step == "diagnostics":
        diagnostics(root)
    else:
        # Every live phase owns a search cluster. Concurrent fixtures can exhaust Docker memory.
        with (root / "replay.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run_phase(args)


def run_phase(args):
    """Use the unchanged grader and keep every classification in its own phase folder."""
    root = args.root
    if args.step == "reference":
        if (root / "qualified").exists():
            raise FileExistsError(root / "qualified")
        grade(root / "reference", args.archive, args.previous, root / "qualified", None)
    elif args.step == "controls":
        qualify(root, args.archive, args.previous, "controls")
    elif args.step == "retry-search":
        retry_search(root, args.archive, args.previous)
    elif args.step == "report":
        dump(root / "results.json", report(root, args.previous))
    else:
        if (root / "grades" / args.step).exists():
            raise FileExistsError("Use a new replay root to preserve the first observation")
        names = TARGETED.get(args.step)
        grade(root / "copies" / args.step, args.archive, args.previous, root / "grades" / args.step, names)


if __name__ == "__main__":
    main()
