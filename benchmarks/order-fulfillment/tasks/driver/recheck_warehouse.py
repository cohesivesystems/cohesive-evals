"""Replay earlier public graders on an unchanged, qualified warehouse reference."""
import argparse
from pathlib import Path
import subprocess
import sys

from author_database import POSTGRES_ENV, carried_database
from grade_release import command, compiled_host
from participant import files
from transfer import MATCHED, NODE, digest, grade, read_json, record, sha

TASKS = Path(__file__).resolve().parents[1]


def historical(work, image, handoff):
    """Recheck import timing and atomic recovery separately on fresh pre-import restores."""
    sys.path.insert(0, str(TASKS / "historical"))
    import commit_fault
    import verify
    from qualify import WrongObservation

    checkpoint = read_json(handoff / "checkpoint.json")
    results = {}
    with compiled_host(work, image=image, runtime=NODE, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        for name, run in (("import", verify.exercise), ("abort", commit_fault.exercise)):
            with carried_database(host, handoff / "database.dump", checkpoint["databaseSha256"]) as db:
                command(host, *NODE.program, "--migrate")
                try:
                    results[name] = run(host, db, runtime=NODE)
                except WrongObservation as error:
                    return dict(kind="behavioral", case=name, failure=error.result)
    return dict(kind="passed", **results)


def recheck(current, transfer, handoff, output):
    """Require matching source and fixture identities, then report each prior result without editing the reference."""
    checkpoint = read_json(current / "checkpoint.json")
    arm = checkpoint["arm"]
    work = current / "work"
    image = read_json(MATCHED)["images"][arm]
    if checkpoint["kind"] != "passed" or checkpoint["mode"] != "reference" or files(work) != checkpoint["source"]:
        raise ValueError("Expected an unchanged passing reference")
    entry = read_json(handoff / "checkpoint.json")
    if entry["arm"] != arm or entry["image"] != image or checkpoint["image"] != image:
        raise ValueError("Wrong warehouse condition or image")
    prior = transfer / "qualification" / arm
    ranked = read_json(prior / "ranked/checkpoint.json")
    if entry["inputDatabaseSha256"] != ranked["databaseSha256"] or digest(handoff / "work") != ranked["source"]:
        raise ValueError("Historical input belongs to a different transfer")
    if checkpoint["task"] not in ("historical", "search-cutover"):
        raise ValueError("Unknown warehouse depth")
    output.mkdir(parents=True)
    results = {}
    for task in ("partial-release", "remainder", "ranked", "historical"):
        if task == checkpoint["task"]:
            break
        try:
            if task == "historical":
                result = historical(work, image, handoff)
            else:
                result = grade(work, image, task=task, folder=prior / task, arm=arm, runtime=NODE, tests=False)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            result = dict(kind="setup", detail=str(error))
        record(output / (task + ".json"), result)
        results[task] = result["kind"]
        print(arm, checkpoint["task"], task, result["kind"], flush=True)
    record(output / "summary.json", dict(checkpoint=sha(current / "checkpoint.json"), results=results))
    return all(kind == "passed" for kind in results.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("current", "transfer", "handoff", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    passed = recheck(args.current.resolve(), args.transfer.resolve(), args.handoff.resolve(), args.output.resolve())
    sys.exit(0 if passed else 1)
