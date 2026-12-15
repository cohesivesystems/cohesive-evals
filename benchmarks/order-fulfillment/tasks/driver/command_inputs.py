"""Stage independent map and test treatments from transfer-03 archives without author calls."""
import argparse
from pathlib import Path
import shutil

from transfer import DOTNET, HERE, MATCHED, digest, grade, read_json, record, sha

CAMPAIGN = HERE.parents[1] / "campaigns/transfer-04"
FACTORS = {"baseline": (False, False), "map": (True, False),
           "fixture": (False, True), "both": (True, True)}


def prepare(root, qualified):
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
        record(folder / "checkpoint.json", dict(databaseSha256=sha(snapshot)))
        pin = plan["independent"][task] = dict(database=sha(snapshot), sources={})
        for kind in ("plain", "fixture"):
            work = folder / kind
            shutil.copytree(parent, work, ignore=shutil.ignore_patterns("tests"))
            tests = Path("tests/Fulfillment.Tests")
            # The no-fixture arm always gets the original runner, even after partial release.
            if kind == "plain":
                shutil.copytree(starter / tests, work / tests)
            else:
                shutil.copytree(CAMPAIGN / "fixture", work / tests)
                for name in ("Fulfillment.Tests.csproj", "packages.lock.json"):
                    shutil.copyfile(released / tests / name, work / tests / name)
            pin["sources"][kind] = digest(work)
    record(root / "candidate.json", plan)
    return plan


def qualify(root, plan):
    """Exercise the supplied fixture on both pre-change databases using the participant test path."""
    for task in plan["tasks"]:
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
    args = parser.parse_args()
    qualify(args.root.resolve(), prepare(args.root.resolve(), args.qualified.resolve()))
