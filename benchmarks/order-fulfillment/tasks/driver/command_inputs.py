"""Stage independent map and test treatments from transfer-03 archives without author calls."""
import argparse
import shutil
from pathlib import Path

from sdk_release import upgrade
from transfer import (
    COMMANDS,
    DOTNET,
    HERE,
    MATCHED,
    digest,
    grade,
    read_json,
    record,
    sha,
)

CAMPAIGN = HERE.parents[1] / "campaigns/transfer-04"
SNAPSHOT = HERE.parent / "sku-substitution/comparison/SnapshotComparison.cs"
FACTORS = {"baseline": (False, False), "map": (True, False),
           "fixture": (False, True), "both": (True, True)}


def stage_compact(work, parent, starter, released, *, fixture=True, historical=False):
    """Create an author workspace with runnable checks unless explicitly staging a control."""
    shutil.copytree(parent, work, ignore=shutil.ignore_patterns("tests"))
    tests = Path("tests/Fulfillment.Tests")
    if not fixture:
        shutil.copytree(starter / tests, work / tests)
        return
    shutil.copytree(CAMPAIGN / "fixture", work / tests)
    if not historical:
        shutil.copyfile(SNAPSHOT, work / tests / SNAPSHOT.name)
    for name in ("Fulfillment.Tests.csproj", "packages.lock.json"):
        shutil.copyfile(released / tests / name, work / tests / name)


def prepare(root, qualified, feed=None):
    """Pin two business checkpoints, varying only the test directory within each task."""
    base = read_json(MATCHED)
    evidence = read_json(CAMPAIGN.parent / "transfer-03/results.json")["cohesive-compact"]
    arm = qualified / "qualification/cohesive-compact"
    starter = qualified / "dotnet/cohesive-compact"
    released = arm / "partial-release/work"
    if digest(starter) != evidence["starter"]["source"] or digest(released) != evidence["partial-release"]["source"]:
        raise ValueError("Qualified application drift")
    plan = {k: base[k] for k in ("models", "limit", "seconds", "accounting", "sdk", "execServer", "repeats")}
    tasks = ["partial-release", "remainder"]
    plan.update(arms=list(FACTORS), tasks=tasks, seed=2899, images={"dotnet": base["images"]["dotnet"]},
                requests={k: base["requests"][k] for k in tasks}, mapHash=sha(CAMPAIGN / "map.md"),
                independent={})
    for task in tasks:
        parent = starter if task == "partial-release" else released
        folder = root / "inputs" / task
        folder.mkdir(parents=True)
        snapshot = folder / "database.dump"
        shutil.copyfile(arm / task / "database.dump", snapshot)
        if sha(snapshot) != evidence[task]["databaseSha256"]:
            raise ValueError("Business checkpoint drift")
        record(folder / "checkpoint.json", {"databaseSha256": sha(snapshot)})
        pin = plan["independent"][task] = {"database": sha(snapshot), "sources": {}}
        for kind in ("plain", "fixture"):
            work = folder / kind
            stage_compact(work, parent, starter, released, fixture=kind == "fixture", historical=True)
            pin["sources"][kind] = digest(work)
    if plan != read_json(COMMANDS):
        raise ValueError("The original transfer-04 inputs changed")
    if feed is not None:
        update_cancellation(root, plan, feed)
    # Keep an ordinary compact starter outside the randomized author cells.
    shutil.copytree(root / "inputs/partial-release/fixture", root / "dotnet/cohesive-compact")
    record(root / "candidate.json", plan)
    return plan


def update_cancellation(root, plan, feed):
    """Upgrade only the SDK packages and offline locks on verified transfer-04 copies."""
    manifest = CAMPAIGN.parent / "transfer-05/dependency-manifest.json"
    previous = plan["sdk"][:8]
    plan["sdk"] = read_json(manifest)["sourceRevision"]
    plan["manifest"] = sha(manifest)
    plan["blockTasks"] = plan["tasks"]
    plan["tasks"] = ["remainder"]
    for task, pin in plan["independent"].items():
        for kind in pin["sources"]:
            work = root / "inputs" / task / kind
            upgrade(work, feed, previous, plan["manifest"], include_tests=True)
            pin["sources"][kind] = digest(work)


def qualify(root, plan):
    """Exercise the supplied fixture on both pre-change databases using the participant test path."""
    for task in plan["independent"]:
        folder = root / "inputs" / task
        result = grade(folder / "fixture", plan["images"]["dotnet"], task=task, folder=folder,
                       arm="cohesive-compact", runtime=DOTNET, tests=True)
        record(root / (task + "-fixture.json"), result)
        print(task, result["kind"], flush=True)
        if result["kind"] != "passed":
            raise RuntimeError(str(result)[-1300:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("qualified", type=Path)
    parser.add_argument("--feed", type=Path, help="Use the pinned transfer-05 SDK release")
    args = parser.parse_args()
    qualify(args.root.resolve(), prepare(args.root.resolve(), args.qualified.resolve(), args.feed))
