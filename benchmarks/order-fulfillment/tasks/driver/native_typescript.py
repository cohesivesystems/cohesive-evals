"""Stage locked native scheduler packages on the original TypeScript durability fixtures."""
import argparse
import asyncio
from functools import partial
from pathlib import Path
import shutil
import sys

from author_database import seed_for
from author_typescript import ARMS, CALIBRATION, ROOT, assess, author, files, prepare, read_json, record, sha

PILOT = ROOT / "durability/typescript"
NATIVE = PILOT / "native"
ENGINES = {
    "conventional-typescript": "Temporal TypeScript SDK with a real Worker, workflow and activities. "
        "A local Temporal dev server runs at 127.0.0.1:7233 in namespace default and survives host kills. "
        "Use TEMPORAL_ADDRESS. Use bounded activity timeouts so lost workers recover within the deadline.",
    "effect": "Effect Workflow with Activity and PostgreSQL-backed Effect Cluster "
        "(ClusterWorkflowEngine and SingleRunner, @effect/sql-pg).",
    "alchemy": "Alchemy Domain's @alchemy.run/domain/EffectCluster sagaEngine wrapping PostgreSQL-backed "
        "Effect Cluster (ClusterWorkflowEngine and SingleRunner, @effect/sql-pg). Run the actual workflow "
        "and its activities through that saga engine.",
}


def task(arm):
    """Keep public requirements fixed and vary the required native integration."""
    original = (PILOT / "task.md").read_text()
    constraint = "Use the existing PostgreSQL instance as the only durable infrastructure and the installed packages."
    return original.replace(constraint, "Use " + ENGINES[arm] + """
The prescribed engine must own workflow history, recovery and execution of separate business activities.
PostgreSQL may store admission, results and idempotency receipts. Do not substitute a SQL phase machine.
Run the worker in the API process. Services stay available. Place post-effect hooks after the effect
commits but before the activity returns to the engine. Use the installed locked packages.""").replace(
        "before advancing to the next step.", "before reporting activity success.")


def stage_inputs(arm, output, temporal_image, *, image=None):
    """Prepare a verified starting tree, independent seed, task and optional Temporal service."""
    roots, image = prepare(arm, output, packages=NATIVE / arm, image=image)
    work = output / "trees" / arm / "work"
    work.parent.mkdir(parents=True)
    (roots / arm).rename(work)
    stage = output / "stage"
    folder = stage / "evidence" / arm
    folder.mkdir(parents=True)
    (stage / "task.md").write_text(task(arm))
    archive, digest = seed_for("conventional")
    shutil.copyfile(archive, folder / "database.dump")
    record(folder / "checkpoint.json", dict(source=files(work), databaseSha256=digest, temporalImage=temporal_image))
    return stage, image


def main():
    """Start one isolated development turn or grade the existing snapshot without a model call."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--temporal-image")
    parser.add_argument("--grade-to", type=Path)
    args = parser.parse_args()
    arm = args.arm
    output = args.output.resolve()
    if bool(args.temporal_image) != (arm == "conventional-typescript"):
        parser.error("Supply --temporal-image only for conventional-typescript")
    if args.grade_to:
        sys.path.insert(0, str(PILOT))
        from recovery import grade
        stage = output / "stage"
        dispatch = read_json(output / "session/dispatch.json")
        if (sha(args.binary) != dispatch["execServerSha256"] or dispatch.get("temporalImage") != args.temporal_image
                or not dispatch["packet"].startswith(CALIBRATION.prompt(task(arm)))):
            raise ValueError("Native dispatch settings changed")
        assess(arm, output, args.grade_to.resolve(), stage=stage, grader=partial(grade, temporal_image=args.temporal_image, native=True))
        return
    stage, image = stage_inputs(arm, output, args.temporal_image)
    asyncio.run(author(arm, output / "trees", args.binary.resolve(), output / "session",
                       None, None, stage=stage, policy=CALIBRATION, node_image=image))


if __name__ == "__main__":
    main()
