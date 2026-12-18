"""Run one seeded, matched fulfillment sequence per model, repeat and stack."""
import argparse
import asyncio
from functools import partial
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import continue_typescript as continuation
from author_database import POSTGRES_ENV, carried_database, seed_for
from author_session import CALIBRATION, SECONDS, author, record
from author_typescript import ARMS, NODE, assess
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness import claude, codex
from cohesive_evals.harness.sandbox import files
from cohesive_evals.harness.schedule import blocks
from grade_release import DLL, DOTNET, command, compiled_host, exercise, http, serve

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.append(str(REPO / "benchmarks/sdk-discovery"))
from trial import TOOLS, ROOT, sidecar, verify

PLAN = REPO / "experiments/fulfillment-transfer-v1.json"
RESTART = REPO / "experiments/fulfillment-transfer-v2.json"
MATCHED = REPO / "experiments/fulfillment-transfer-v3.json"
COMMANDS = REPO / "experiments/fulfillment-transfer-v4.json"
CANCELLATION = REPO / "experiments/fulfillment-transfer-v5.json"
MAP = HERE.parents[1] / "campaigns/transfer-04/map.md"
NODE_ARMS = frozenset(ARMS) | {"alchemy-native"}
PARENT = {"partial-release": None, "remainder": "partial-release",
          "ranked": "remainder", "dispatch-view": "partial-release"}


def schedule(plan):
    """Randomize arms per model and repeat while keeping dependencies within one trajectory."""
    if "independent" in plan:
        # Preserve the original randomized cancellation order when omitting partial-release sessions.
        tasks = plan.get("blockTasks", plan["tasks"])
        for row in blocks(list(plan["models"]), tasks, plan["arms"], plan["repeats"], plan["seed"]):
            if row["task"] in plan["tasks"]:
                yield row
        return
    for row in blocks(list(plan["models"]), ["sequence"], plan["arms"], plan["repeats"], plan["seed"]):
        for task in plan["tasks"]:
            yield dict(row, task=task, id=row["id"].replace("sequence", task))


def digest(folder):
    """Hash the full relative file manifest, independent of the local staging root."""
    return hashlib.sha256(json.dumps(files(folder), sort_keys=True).encode()).hexdigest()


def command_packet(task, arm, plan):
    """Include the same inline navigation aid in both map cells, charging it as input."""
    packet = request(task, False, plan)
    if arm in {"map", "both"}:
        if sha(MAP) != plan["mapHash"]:
            raise ValueError("Application map drift")
        packet += "\n" + MAP.read_text()
    return packet


def verify_commands(root, plan):
    """Check both isolated task baselines and the offline fixture before any author call."""
    if read_json(root / "candidate.json") != plan:
        raise ValueError("Prepared command cohort differs from the frozen plan")
    for task, pin in plan["independent"].items():
        folder = root / "inputs" / task
        command_packet(task, "both", plan)
        if read_json(root / (task + "-fixture.json"))["kind"] != "passed":
            raise ValueError(f"Unqualified fixture for {task}")
        if sha(folder / "database.dump") != pin["database"]:
            raise ValueError(f"Database drift for {task}")
        for kind, expected in pin["sources"].items():
            if digest(folder / kind) != expected:
                raise ValueError(f"Source drift for {task} {kind}")
    subprocess.run(["docker", "image", "inspect", plan["images"]["dotnet"]],
                   stdout=subprocess.DEVNULL, check=True)


def verify_matched(root, plan):
    """Check all qualified inputs before spending any of the matched cohort's quota."""
    for arm in plan["arms"]:
        initial(root, arm, plan)
        if arm != "alchemy":
            if sha(root / "qualification" / arm / "starter.dump") != plan["starterDatabases"][arm]:
                raise ValueError(f"Qualified database drift for {arm}")
    for task in plan["tasks"]:
        request(task, False, plan)
    for image in plan["images"].values():
        subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL, check=True)


def verify_restart(root, plan):
    """Reject substituted starters, tools or exporter files before spending controller quota."""
    for name, expected in plan["workspace"].items():
        if digest(root / name) != expected:
            raise ValueError(f"Workspace input drift for {name}")
    if sha(root / "cohesive") != plan["launcher"]:
        raise ValueError("CLI launcher drift")
    for arm in plan["arms"]:
        initial(root, arm, plan)
    if plan["tools"] != TOOLS:
        raise ValueError("MCP inventory drift")


def workspace_base(root, output, plan):
    """Create the read-only launch manifest used by the existing isolated refresh helper."""
    server = dict(command="docker", args=[
        "run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--tmpfs", "/tmp",
        "-v", f"{root / 'server'}:/tool:ro", "-v", f"{root / 'dotnet/cohesive'}:/work:ro",
        plan["images"]["mcp"], "dotnet", "/tool/Cohesive.Adapters.Mcp.Development.dll",
        "/work", "artifacts/development.json"])
    path = output / "workspace.json"
    record(path, dict(mcpServers=dict(cohesive=server)))
    return path


def catalog(inputs, work):
    """Mount the exact CLI and read-only MCP catalog used for the isolated discovery study."""
    discovery = dict(server=sidecar(inputs, work), tools=TOOLS)
    # Only the pinned, read-only tool distribution can supply this template.
    if (inputs / "tools/Cohesive.Sdk.Cli/templates/publication-test/.template.config/template.json").is_file():
        discovery["publicationTemplate"] = True
    return discovery, ["-v", f"{inputs}/tools/Cohesive.Sdk.Cli:/sdk-cli:ro",
                       "-v", f"{ROOT}/cohesive:/usr/local/bin/cohesive:ro"]


def request(task, node, plan):
    """Use the shared business request with stack-specific launch and test entry points."""
    path = HERE / "partial-release.md" if task == "partial-release" else HERE.parent / task / "task.md"
    if sha(path) != plan["requests"][task]:
        raise ValueError("Task drift")
    packet = path.read_text()
    if node:
        packet = packet.replace("dotnet <application.dll>", "node dist/server.js")
    else:
        packet += "\nUse dotnet <application.dll> --migrate for the repeatable upgrade, including a no-op if needed."
    return packet + "\nInclude tests for this change. The upgrade must work on the supplied database.\n"


def initial(root, arm, plan):
    """Resolve both Cohesive exposures to a single verified application tree."""
    name = "cohesive" if arm == "cohesive-mcp" else arm
    source = root / "dotnet" / name
    if arm in NODE_ARMS:
        source = root / ("initial-" + name) / "inputs" / name
    if digest(source) != plan["sources"][name]:
        raise ValueError(f"Initial source drift for {arm}")
    return source


def seed_dotnet(host, orders, inventory, reservations):
    """Use the maintained additive seed path on a restored .NET database."""
    seed = dict(orders=orders, inventory=inventory, reservations=reservations)
    command(host, "sh", "-ec", 'printf "%s" "$1" >/tmp/facts.json', "sh", json.dumps(seed))
    command(host, "env", "FULFILLMENT_SETUP=1", "dotnet", DLL, "--seed", "/tmp/facts.json")


def advance(host, db, task, runtime):
    """Carry committed business facts through real public commands and cold restarts."""
    if task == "ranked":
        continuation.cancel(host, db, runtime=runtime)
        return
    if task == "remainder":
        if runtime == NODE:
            continuation.ship(host, db)
            return
        seed_dotnet(host, [], [dict(sku="widget", available=7)],
                    [dict(id="res-legacy", orderId="legacy", sku="widget", quantity=3)])
        with serve(host):
            if http(host, "release-quantity", 2)[0] != 200 or http(host, "ship", 1)[0] != 200:
                raise ValueError("Partial shipment failed")
        with serve(host):
            rows = [dict(id="res-legacy", sku="widget", quantity=3, availableStock=7)]
            details = continuation.get(host, "/orders/legacy/details")
            if details != (200, dict(id="legacy", status="Packed", reservations=rows)):
                raise ValueError("Inherited ledger lost")
    elif runtime == NODE:
        continuation.sql(db, "INSERT INTO orders(id,status,remaining) VALUES ('control','Packed',4)")
    else:
        seed_dotnet(host, [dict(id="control", status="Packed", remaining=4)], [], [])
    with serve(host, runtime=runtime):
        if http(host) != (200, continuation.PARTIAL):
            raise ValueError("Partial state lost across restart")
        control = dict(id="control", status="Packed", held=False, remaining=4, released=0)
        if task == "dispatch-view" and http(host, key="control") != (200, control):
            raise ValueError("Control order missing")


def checkpoint(root, row, plan, folder, work, image, runtime):
    """Rebuild a verified parent on its clean input database. Never carry author experiments."""
    arm, task = row["arm"], row["task"]
    parent = PARENT[task]
    dump = folder / "database.dump"
    if "independent" in plan:
        # All cancellations start from the same qualified release, never from another author.
        origin = root / "inputs" / task
        kind = "fixture" if arm in {"fixture", "both"} else "plain"
        pin = plan["independent"][task]
        shutil.copytree(origin / kind, work)
        shutil.copyfile(origin / "database.dump", dump)
        if digest(work) != pin["sources"][kind] or sha(dump) != pin["database"]:
            raise ValueError("Independent checkpoint drift")
        return {}
    if parent is None:
        shutil.copytree(initial(root, arm, plan), work)
        if arm in {"alchemy-native", "cohesive-compact"}:
            # A qualified warehouse includes the starter's real storage and historical events.
            archive = root / "qualification" / arm / "starter.dump"
            expected = plan["starterDatabases"][arm]
        else:
            fixture = "cohesive" if arm == "cohesive-machine" else arm
            archive, expected = seed_for("conventional" if runtime == NODE else fixture)
        shutil.copyfile(archive, dump)
        if sha(dump) != expected:
            raise ValueError("Seed drift")
        return {}
    prior = folder.parents[3] / row["id"].replace(task, parent)
    result = read_json(prior / "result.json")
    if result["grade"] != "passed":
        return None
    # Dispatch branches from the same partially shipped input, even when remainder fails.
    origin = prior / "stage/evidence" / arm
    if task == "dispatch-view":
        origin = prior.parent / row["id"].replace(task, "remainder") / "stage/evidence" / arm
    archive = origin / "database.dump"
    expected = read_json(origin / "checkpoint.json")["databaseSha256"]
    if sha(archive) != expected:
        raise ValueError("Parent database drift")
    source = prior / "trees" / arm / "work"
    if digest(source) != result["source"]:
        raise ValueError("Parent source drift")
    shutil.copytree(source, work)
    patch = prior / "evidence/submission.patch"
    if sha(patch) != result["patch"]:
        raise ValueError("Parent patch drift")
    if patch.stat().st_size:
        subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)
    metadata = advance_database(work, image, runtime, task, archive, expected, dump)
    return dict(metadata, parentPatch=result["patch"])


def advance_database(work, image, runtime, task, archive, expected, dump):
    """Rebuild a parent and advance its verified database with the public transfer operations."""
    logical = task == "dispatch-view"
    with compiled_host(work, image=image, runtime=runtime, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        with carried_database(host, archive, expected, dump, logical=logical) as db:
            command(host, *runtime.program, "--migrate")
            advance(host, db, task, runtime)
    metadata = dict(inputDatabaseSha256=expected)
    if logical:
        metadata.update(logicalReplication=True, fixturePositionKey=continuation.POSITION_KEY)
    return metadata


def grade(work, image, *, task, folder, arm, runtime, tests):
    """Exercise the same HTTP checks on both runtimes and run participant tests separately."""
    if task != "partial-release" or tests:
        fixture = "cohesive" if arm == "cohesive-compact" else arm
        return continuation.grade_task(work, image, task=task, folder=folder, tests=tests,
                                       runtime=runtime, arm="conventional" if runtime == NODE else fixture)
    checkpoint = read_json(folder / "checkpoint.json")
    with compiled_host(work, image=image, runtime=runtime, environment=POSTGRES_ENV) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        with carried_database(host, folder / "database.dump", checkpoint["databaseSha256"]):
            try:
                return exercise(host, ["--migrate"], runtime=runtime)
            except subprocess.CalledProcessError as error:
                if error.cmd[-1] == "--migrate":
                    return dict(kind="migration", detail=str(error))
                raise
            except RuntimeError as error:
                if str(error).startswith("Host readiness failed"):
                    return dict(kind="startup", detail=str(error))
                raise


def sizes(work):
    """Count nonblank application and test source lines separately, including comments."""
    counts = dict(production=0, tests=0)
    for path in work.rglob("*"):
        parts = path.relative_to(work).parts
        if set(parts) & {"bin", "obj", "node_modules", "dist", ".git", "packages"}:
            continue
        if path.suffix not in {".cs", ".ts", ".js", ".mjs", ".cjs", ".sql"} or not path.is_file():
            continue
        key = "tests" if "tests" in parts or ".test." in path.name else "production"
        counts[key] += sum(bool(line.strip()) for line in path.read_text().splitlines())
    return counts


def run(root, inputs, binary, plan, row):
    """Dispatch once per isolated slot, allowing an interrupted grade to reuse the saved session."""
    arm, model, task = row["arm"], row["model"], row["task"]
    node = arm in NODE_ARMS
    runtime = NODE if node else DOTNET
    image = plan["images"][arm if node else "dotnet"]
    output = root / "transfer" / row["id"]
    stage = output / "stage"
    folder = stage / "evidence" / arm
    work = output / "trees" / arm / "work"
    session = output / "session"
    frozen = output / "evidence"
    result = output / "result.json"
    if result.exists():
        return read_json(result)
    if not (folder / "checkpoint.json").exists():
        folder.mkdir(parents=True, exist_ok=False)
        metadata = checkpoint(root, row, plan, folder, work, image, runtime)
        if metadata is None:
            record(result, dict(row, grade="blocked", parent=PARENT[task]))
            return read_json(result)
        if not node:
            metadata.update(authorImage=image)
        record(folder / "checkpoint.json", dict(metadata, source=files(work), databaseSha256=sha(folder / "database.dump")))
        packet = command_packet(task, arm, plan) if "independent" in plan else request(task, node, plan)
        (stage / "task.md").write_text(packet)
    if not session.exists():
        options = {}
        if arm == "cohesive-mcp":
            if "workspace" in plan:
                options = dict(template=inputs / "template", base=workspace_base(inputs, output, plan),
                               workspace_tools=plan["tools"])
            else:
                options = dict(catalog=partial(catalog, inputs))
        options.setdefault("template", None)
        options.setdefault("base", None)
        asyncio.run(author(arm, output / "trees", binary, session, stage=stage, **options,
                           policy=CALIBRATION, node_image=image if node else None,
                           author_image=None if node else image, claude=model == "claude",
                           dotnet_test_instructions="Run dotnet run --project tests/Fulfillment.Tests."))
    saved = read_json(session / "session.json")
    if saved["stop"] not in {"completed", "token-budget", "wall-budget"}:
        raise RuntimeError("Controller stopped: " + saved["stop"])
    if not frozen.exists():
        condition = "cohesive-compact" if "independent" in plan else arm
        grader = partial(grade, task=task, folder=folder, arm=condition, runtime=runtime)
        assess(arm, output, frozen, stage=stage, grader=grader, sdk=None if node else image)
    status = read_json(frozen / "grade.json")["kind"]
    tests = read_json(frozen / "tests.json")["kind"]
    summary = dict(row, grade=status, tests=tests, source=digest(work), patch=sha(frozen / "submission.patch"),
                   before=sizes(work), after=sizes(session / "work"), stop=saved["stop"],
                   tokens=saved["budget"]["charged"], gross=saved["usage"]["totalTokens"],
                   seconds=saved["elapsedSeconds"])
    record(result, summary)
    return summary


def cohort_options(parser):
    """Share frozen plan selectors between the runner and its offline report."""
    cohort = parser.add_mutually_exclusive_group()
    for flag, path in (("restart", RESTART), ("matched", MATCHED), ("commands", COMMANDS),
                       ("cancellation", CANCELLATION)):
        cohort.add_argument("--" + flag, dest="cohort", action="store_const", const=path,
                            default=PLAN, help="Use " + path.name)


def main():
    """Verify the frozen study settings, then run the selected model lane in seeded order."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("model", choices=["codex", "claude"])
    parser.add_argument("--first", action="store_true", help="Stop after controller admission and one grade")
    cohort_options(parser)
    args = parser.parse_args()
    plan = read_json(args.cohort)
    if args.model not in plan["models"]:
        parser.error("Controller excluded from this cohort")
    if "independent" in plan:
        verify_commands(args.root, plan)
    elif args.cohort == MATCHED:
        verify_matched(args.root, plan)
    elif args.cohort == RESTART:
        if args.root.resolve() != args.inputs.resolve():
            parser.error("Use the same prepared transfer-02 directory for root and inputs")
        verify_restart(args.root, plan)
    else:
        verify(args.inputs)
    version = subprocess.check_output([args.model, "--version"], text=True).strip()
    model = claude.MODEL if args.model == "claude" else codex.MODEL
    if (plan["models"][args.model] != [version, model] or sha(args.binary) != plan["execServer"]
            or (args.cohort == PLAN and sha(args.inputs / "inputs.json") != plan["sdk"])
            or (plan["accounting"], plan["limit"], plan["seconds"]) != (CALIBRATION.name, CALIBRATION.limit, SECONDS)):
        raise ValueError("Study inputs or controller changed")
    for row in schedule(plan):
        if row["model"] == args.model:
            result = run(args.root.resolve(), args.inputs.resolve(), args.binary.resolve(), plan, row)
            print(row["id"], result["grade"], flush=True)
            if result["grade"] == "setup" or result.get("tests") == "setup":
                raise RuntimeError("Review setup failure before continuing")
            if args.first:
                break


if __name__ == "__main__":
    main()
