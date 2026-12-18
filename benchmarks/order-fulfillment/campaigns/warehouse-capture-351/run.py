"""Freeze warehouse inputs and run one isolated author or live grade at a time."""
import argparse
import asyncio
from contextlib import nullcontext
import random
import shutil
import sys
import subprocess
from pathlib import Path

from author_database import POSTGRES_ENV, carried_database
from author_session import CALIBRATION, author, tool_digest
from cohesive_evals.harness.codex import MODEL, SECONDS
from cohesive_evals.harness.sandbox import SDK
from grade_release import DOTNET, command, compiled_host
from qualify_warehouse import HISTORY, SEARCH, TASKS, task_packet
from transfer import NODE, catalog, files, read_json, record, sha, sizes
from warehouse_search import IMAGE

CS = "cohesive-mcp"
ARMS = [CS, "alchemy-native", "alchemy"]
TOOLS = "check compare compatibility impact inspect learn lookup references resolve trace_post workspace".split()


def freeze(root, ranked, history, typescript):
    """Check handoffs and freeze each prompt, database, file manifest and blocked order."""
    for task in (HISTORY, SEARCH):
        for arm in ARMS:
            work = root / "trees" / task / arm / "work"
            stage = root / "stages" / task / arm
            evidence = stage / "evidence" / arm
            evidence.mkdir(parents=True, exist_ok=True)
            if arm == CS:
                parent = TASKS / HISTORY / "evidence/cohesive" if task == HISTORY else history
                expected = read_json(parent / ("checkpoint.json" if task == HISTORY else "report.json"))
                actual = files(work if task == HISTORY else work / "src/Fulfillment.Application")
                if {k: v for k, v in actual.items() if k.endswith(".cs")} != {
                    k: v for k, v in expected["source"].items() if k.endswith(".cs")
                }:
                    raise ValueError("C# source differs from qualified handoff")
                packet = (TASKS / task / "task.md").read_text()
                packet += "\nSupport dotnet src/Fulfillment.Application/bin/Debug/net10.0/Fulfillment.Application.dll --migrate for the repeatable upgrade, even if a no-op.\n"
            else:
                parent = ranked / f"handoff-{arm}" if task == HISTORY else typescript / f"{arm}-historical-reference"
                expected = read_json(parent / "checkpoint.json")
                if expected["arm"] != arm or files(parent / "work") != expected["source"]:
                    raise ValueError("TypeScript parent drift")
                shutil.copytree(parent / "work", work)
                packet = task_packet(task)
            snapshot = parent / "database.dump"
            if sha(snapshot) != expected["databaseSha256"]:
                raise ValueError("Database drift")
            shutil.copyfile(snapshot, evidence / snapshot.name)
            record(evidence / "checkpoint.json", dict(source=files(work), image=expected.get("image"),
                                                      databaseSha256=sha(snapshot)))
            (stage / "task.md").write_text(packet + "\nInclude tests. The upgrade must work on the supplied database.\n")
    rng = random.Random(351)
    order = []
    for block in range(1, 6):
        for task in (HISTORY, SEARCH):
            for arm in rng.sample(ARMS, len(ARMS)):
                order.append([block, task, arm])
    record(root / "order.json", order)


def pins(root, binary):
    """Fingerprint all staged task inputs and the binaries actually mounted during authoring."""
    return dict(model=MODEL, seconds=SECONDS, tokens=CALIBRATION.limit, policy=CALIBRATION.name,
                sdk="55be18669b2ee18572310520f4b2050b1c26ec9c",
                harness=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=TASKS, text=True).strip(),
                controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                execServer=sha(binary), dotnet=SDK, search=IMAGE, tools=TOOLS,
                discovery=tool_digest(root / "tools"), snapshot=sha(root / "packages.json"),
                order=sha(root / "order.json"), stages=tool_digest(root / "stages"),
                inputs={f"{task}/{arm}": dict(lines=sizes(root / "trees" / task / arm / "work"),
                                              source=tool_digest(root / "trees" / task / arm / "work"),
                                              database=sha(root / "stages" / task / arm / "evidence" / arm / "database.dump"),
                                              task=sha(root / "stages" / task / arm / "task.md"))
                        for task in (HISTORY, SEARCH) for arm in ARMS})


def dispatch(root, binary, task, arm, output):
    """Use the same controller and budget, mounting discovery only for C#."""
    if pins(root, binary) != read_json(root / "pins.json"):
        raise ValueError("Campaign inputs have changed since freeze")
    stage = root / "stages" / task / arm
    checkpoint = read_json(stage / "evidence" / arm / "checkpoint.json")

    def discovery(work):
        """Require the independently verified tool inventory for this package revision."""
        config, mounts = catalog(root, work)
        return dict(config, tools=TOOLS), mounts

    asyncio.run(author(arm, root / "trees" / task, binary, output, None, None, stage=stage,
                       search=task == SEARCH, policy=CALIBRATION, node_image=checkpoint["image"],
                       catalog=discovery if arm == CS else None))


def grade(root, task, arm, output, control):
    """Build cleanly and reapply upgrades twice before exercising the common HTTP contract."""
    sys.path.insert(0, str(TASKS / task))
    import verify
    from qualify import WrongObservation

    parent = root / "stages" / task / arm / "evidence" / arm
    prior = read_json(parent / "checkpoint.json")
    runtime = DOTNET if arm == CS else NODE
    options = {} if arm == CS else dict(image=prior["image"], environment=dict(
        POSTGRES_ENV, HOME="/tmp", npm_config_offline="true"))
    with compiled_host(output / "work", runtime=runtime, **options) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        cluster = verify.warehouse_search(host) if task == SEARCH else nullcontext()
        try:
            with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db, cluster:
                # Qualified C# references initialize on startup. All submissions have an explicit upgrade.
                if not (control and arm == CS):
                    for _ in range(2):
                        try:
                            upgrade = command(host, *runtime.program, "--migrate", check=False)
                        except subprocess.TimeoutExpired:
                            return dict(kind="migration", detail="Upgrade timed out")
                        if upgrade.returncode:
                            return dict(kind="migration", detail=(upgrade.stdout + upgrade.stderr)[-1600:])
                return verify.exercise(host, db, runtime=runtime)
        except WrongObservation as error:
            return error.result
        except RuntimeError as error:
            if not str(error).startswith("Host readiness failed"):
                raise
            return dict(kind="startup", detail=str(error))


def main():
    """Run a single phase in a fresh interpreter so legacy verify modules cannot collide."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("phase", choices=["freeze", "pin", "author", "grade", "control"])
    parser.add_argument("args", nargs="+")
    options = parser.parse_args()
    root = options.root.resolve()
    if options.phase == "freeze":
        freeze(root, *map(Path, options.args))
        return
    if options.phase == "pin":
        record(root / "pins.json", pins(root, Path(options.args[0])))
        return
    index = int(options.args[0])
    block, task, arm = read_json(root / "order.json")[index]
    control = options.phase == "control"
    output = root / ("controls" if control else "runs") / f"{block}-{task}-{arm}"
    if options.phase == "author":
        dispatch(root, Path(options.args[1]), task, arm, output)
        return
    result = grade(root, task, arm, output, control)
    record(output / "grade.json", result)
    print(index, task, arm, result["kind"], result.get("assertion", ""), flush=True)


if __name__ == "__main__":
    main()
