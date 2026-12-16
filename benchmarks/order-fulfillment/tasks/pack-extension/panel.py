"""Freeze, qualify and compare four fulfillment starters on one new pack extension command."""

import asyncio
import csv
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import transfer as t
from rollback import sql

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.schedule import blocks

HERE = Path(__file__).resolve().parent
PRIVATE = t.REPO / ".benchmark-runs"
ROOT = PRIVATE / "pack-297"
TOOLS = PRIVATE / "atomic-289-tools"
BINARY = Path(
    os.environ.get("PACK_EXEC_SERVER", "/private/tmp/ts168-tools/codex-exec-server-aarch64-unknown-linux-musl")
)
PLAN = read_json(t.MATCHED)
ARMS = ["cohesive", "alchemy-native", "alchemy", "conventional"]
ENV = dict(t.POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")


def runtime(arm):
    """Use each pinned offline runtime for authoring and verification."""
    return t.NODE if arm in t.NODE_ARMS else t.DOTNET


def image(arm):
    """Select a pre-qualified image containing the matching compiler and dependencies."""
    return PLAN["images"][arm if arm in t.NODE_ARMS else "dotnet"]


def freeze(arm):
    """Start from pre-release applications and copy only the verified SDK documentation treatment."""
    folder = ROOT / arm
    work = folder / "starter"
    if arm == "cohesive":
        source = PRIVATE / "atomic-279/paired/dotnet/cohesive-compact"
        archive = PRIVATE / "atomic-279/paired/inputs/partial-release/database.dump"
    elif arm == "conventional":
        source = PRIVATE / "transfer-01/dotnet/conventional"
        archive, _ = t.seed_for("conventional")
    else:
        source = t.initial(PRIVATE / "transfer-03", arm, PLAN)
        archive = (
            PRIVATE / "transfer-03/qualification/alchemy-native/starter.dump"
            if arm == "alchemy-native"
            else t.seed_for("conventional")[0]
        )
    shutil.copytree(source, work)
    if arm == "cohesive":
        import summary_panel as sdk

        sdk.repair.document_http(work)
        for name, changes in sdk.CHANGES.items():
            sdk.repair.document_package(work, name, changes)
        shutil.copyfile(work / "src/Fulfillment.Application/packages.lock.json", work / "packages.lock.json")
        previous = read_json(sdk.EVIDENCE / "enhanced.json")["cases"]["refusal"]
        for name, digest in previous["input"]["packageInputs"].items():
            if name.startswith("packages/") and sha(work / name) != digest:
                raise ValueError(name)
        if sdk.repair.discovery_hash(TOOLS) != previous["parity"]["discoveryHash"]:
            raise ValueError("Tool drift")
    shutil.copyfile(archive, folder / "original.dump")
    print(arm, t.sizes(work))


def tables(arm):
    """Return physical warehouse names for evaluator-owned setup and readback."""
    if arm == "cohesive":
        return "cohesive_orders", "cohesive_reservations", "cohesive_inventory", "order_id", "reservation_id"
    return "orders", "reservations", "inventory", "id", "id"


def seed(db, arm, demo=False):
    """Populate equivalent starting facts after restore, independent of application code."""
    orders, reservations, stock, oid, rid = tables(arm)
    columns, values = (",partition_key,observation_version", ",'local',0") if arm == "cohesive" else ("", "")
    rows = (
        {"pack-demo": (2, 2, 10, 9)}
        if demo
        else {
            "ready": (2, 2, 10, 5),
            "empty": (2, 0, 7, 9),
            "many": (2, 1, 8, 9),
            "held": (2, 2, 10, 9),
            "partial": (1, 2, 10, 9),
            "large": (6, 6, 9, 9),
            "short": (2, 2, 2, 9),
            "limit": (2, 2, 9, 4),
            "draft": (2, 2, 9, 9),
            "race-a": (2, 2, 3, 5),
            "race-b": (2, 2, 3, 5),
            "retry": (4, 4, 1, 5),
            "fault": (3, 3, 6, 9),
        }
    )
    statements = []
    for key, (remaining, qty, available, limit) in rows.items():
        sku = "race-sku" if key.startswith("race-") else key + "-sku"
        status = "Draft" if key == "draft" else "Packed"
        statements.append(
            f"INSERT INTO {orders}({oid},status,shipping_hold,remaining{columns}) "
            f"VALUES ('{key}','{status}',{key == 'held'},{remaining}{values})"
        )
        if key != "race-b":
            statements.append(
                f"INSERT INTO {stock}(sku,available,max_per_order{columns}) "
                f"VALUES ('{sku}',{available},{limit}{values})"
            )
        for n in range(2 if key == "many" else int(qty > 0)):
            statements.append(
                f"INSERT INTO {reservations}({rid},order_id,sku,quantity{columns}) "
                f"VALUES ('r-{key}-{n}','{key}','{sku}',{qty}{values})"
            )
    sql(db, "BEGIN;" + ";".join(statements) + ";COMMIT;")


def prepare(arm):
    """Rehearse additive seeding, visibility and the absent-route negative control."""
    folder = ROOT / arm
    archive = folder / "original.dump"
    work = folder / "starter"
    with t.compiled_host(work, image=image(arm), runtime=runtime(arm), environment=ENV) as (host, build):
        build.check_returncode()
        with t.carried_database(host, archive, sha(archive), folder / "database.dump") as db:
            seed(db, arm, demo=True)
        archive = folder / "database.dump"
        with t.carried_database(host, archive, sha(archive)) as db:
            seed(db, arm)
            with t.serve(host, runtime=runtime(arm)):
                details = t.continuation.get(host, "/orders/ready/details")
                shipping = t.http(host, key="ready")
                negative = t.command(
                    host,
                    "curl",
                    "-sS",
                    "-X",
                    "POST",
                    "-H",
                    "X-Warehouse-Role: supervisor",
                    "-o",
                    "/dev/null",
                    "-w",
                    "%{http_code}",
                    "http://127.0.0.1:5088/orders/ready/extend-pack",
                ).stdout
                print(arm, details, shipping, negative)
                if details[0] != 200 or shipping[0] != 200 or negative != "404":
                    raise ValueError("Unexpected starter fixture")
                dump(
                    folder / "control.json",
                    {
                        "details": details,
                        "shipping": shipping,
                        "missingRoute": negative,
                        "database": sha(archive),
                        "starter": t.digest(work),
                        "image": image(arm),
                    },
                )


def control(arm, *, root=ROOT, scenario=None):
    """Check the full scenario on real storage and starter reads with the new POST simulated."""
    from checks import exercise
    from reference import apply

    if scenario:
        exercise, apply = scenario.exercise, scenario.apply

    folder = root / arm
    archive = folder / "database.dump"
    checks = []
    with t.compiled_host(folder / "starter", image=image(arm), runtime=runtime(arm), environment=ENV) as (
        host,
        build,
    ):
        build.check_returncode()
        with t.carried_database(host, archive, sha(archive)) as db:
            seed(db, arm)
            exercise(host, db, runtime(arm), tables(arm), checks, partial(apply, db, tables(arm)))
    print(arm, len(checks))
    dump(folder / "positive.json", checks)


STYLE = {
    "cohesive": "Use Cohesive Process.Atomic, its entity transitions, a relation query and PostgreSQL binding for the command. Use the existing host identity and an HTTP adapter appropriate for the response contract. No direct SQL in the command.",
    "alchemy-native": "Retain the Alchemy Domain Shipment aggregate as owner of the lifecycle decision. Use the native domain API for the extension decision and preserve event history. Coordinate with the warehouse using the existing PostgreSQL integration.",
    "alchemy": "Use the starter's direct PostgreSQL transaction and SQL approach. Do not add an aggregate framework.",
    "conventional": "Use the starter's conventional C# domain code and Npgsql transaction approach.",
}


def packet(arm):
    """Keep every business requirement identical and specify only the implementation idiom."""
    return (HERE / "task.md").read_text() + "\n" + STYLE[arm] + "\n"


def schedule():
    """Dispatch one randomized block of four independent authors per repeat."""
    return list(blocks(["codex"], ["pack-extension"], ARMS, 5, 297))


def pins():
    """Require checked controls and hash all starters, tools, instructions and private dumps."""
    if sha(BINARY) != PLAN["execServer"]:
        raise ValueError("Exec server drift")
    result = {
        "controller": PLAN["models"]["codex"],
        "binary": sha(BINARY),
        "limit": t.CALIBRATION.limit,
        "schedule": schedule(),
        "sdk": "ebc9922b",
        "runtime": "689adb2b",
        "discovery": "b77c7b00",
        "cli": t.digest(TOOLS / "tools/Cohesive.Sdk.Cli"),
        "wrapper": sha(t.ROOT / "cohesive"),
        "arms": {},
    }
    for arm in ARMS:
        folder = ROOT / arm
        control = read_json(folder / "control.json")
        if control["starter"] != t.digest(folder / "starter") or control["database"] != sha(
            folder / "database.dump"
        ):
            raise ValueError("Starter drift")
        if control["image"] != image(arm) or control["missingRoute"] != "404":
            raise ValueError("Invalid starter control")
        observations = read_json(folder / "positive.json")
        if len(observations) != 38 or observations[-1] != "stored-ready":
            raise ValueError("Incomplete positive control")
        result["arms"][arm] = {
            "control": control,
            "checks": observations,
            "instructions": packet(arm),
            "size": t.sizes(folder / "starter"),
        }
    return result


async def dispatch(row, *, root=ROOT, tools=TOOLS, instructions=None):
    """Start a paid session only for a fresh slot with its own inherited database."""
    arm = row["arm"]
    folder = root / arm
    run = root / row["id"]
    session = run / "session"
    if (session / "session.json").exists():
        return
    stage = run / "stage"
    db = stage / "evidence" / arm
    work = run / "trees" / arm / "work"
    db.mkdir(parents=True)
    shutil.copytree(folder / "starter", work)
    shutil.copyfile(folder / "database.dump", db / "database.dump")
    node = arm in t.NODE_ARMS
    metadata = {} if node else {"authorImage": image(arm)}
    dump(
        db / "checkpoint.json", dict(source=t.files(work), databaseSha256=sha(db / "database.dump"), **metadata)
    )
    (stage / "task.md").write_text(instructions or packet(arm))
    cli = (tools / "tools/Cohesive.Sdk.Cli", t.ROOT / "cohesive") if arm == "cohesive" else None
    await t.author(
        arm,
        run / "trees",
        BINARY,
        session,
        None,
        None,
        stage=stage,
        policy=t.CALIBRATION,
        node_image=image(arm) if node else None,
        author_image=None if node else image(arm),
        cli=cli,
        dotnet_test_instructions="Run dotnet run --project tests/Fulfillment.Tests. Support dotnet <application.dll> --migrate.",
    )
    saved = read_json(session / "session.json")
    print(row["id"], saved["stop"], saved["budget"]["charged"], flush=True)


async def run_all():
    """Validate the frozen inputs before each batch and propagate unexpected session failures."""
    plan = read_json(HERE / "freeze.json")
    width = len(ARMS)
    for offset in range(0, len(plan["schedule"]), width):
        if plan != pins():
            raise ValueError("Inputs changed")
        print("block", offset // width + 1, flush=True)
        outcomes = await asyncio.gather(
            *(dispatch(row) for row in plan["schedule"][offset : offset + width]), return_exceptions=True
        )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome


def grade(work, executable_image, *, arm, tests, root=ROOT, scenario=None):
    """Run independent behavioral and participant evidence against separate clean databases."""
    from checks import WrongObservation, exercise

    if scenario:
        exercise = scenario.exercise

    folder = root / arm
    archive = folder / "database.dump"
    engine = runtime(arm)
    if executable_image != image(arm):
        raise ValueError("Unexpected participant image")
    if tests:
        return t.continuation.grade_task(
            work, executable_image, task="pack-extension", folder=folder, tests=True, runtime=engine
        )
    checks = []
    with t.compiled_host(work, image=executable_image, runtime=engine, environment=ENV) as (host, build):
        if build.returncode:
            return {"kind": "build", "detail": (build.stdout + build.stderr)[-1800:]}
        with t.carried_database(host, archive, sha(archive)) as db:
            seed(db, arm)
            for _ in range(2):
                result = t.command(host, *engine.program, "--migrate", check=False, timeout=60)
                if result.returncode:
                    return {"kind": "migration", "detail": (result.stdout + result.stderr)[-1800:]}
            try:
                exercise(host, db, engine, tables(arm), checks)
            except WrongObservation as error:
                return dict(error.result, checks=checks)
            except RuntimeError as error:
                if str(error).startswith("Host readiness"):
                    return {"kind": "startup", "detail": str(error)}
                raise
    return {"kind": "passed", "checks": checks}


def assess(row, *, root=ROOT, scenario=None):
    """Freeze and replay participant files, verifying controller counters before scoring."""
    arm = row["arm"]
    output = root / row["id"]
    frozen = output / "evidence"
    session = output / "session"
    saved = read_json(session / "session.json")
    if not frozen.exists():
        t.assess(
            arm,
            output,
            frozen,
            stage=output / "stage",
            grader=partial(grade, arm=arm, root=root, scenario=scenario),
            sdk=None if arm in t.NODE_ARMS else image(arm),
        )
    before = t.sizes(root / arm / "starter")
    after = t.sizes(session / "work")
    result = dict(
        row,
        grade=read_json(frozen / "grade.json"),
        tests=read_json(frozen / "tests.json")["kind"],
        before=before,
        after=after,
        stop=saved["stop"],
        patch=sha(frozen / "submission.patch"),
        charged=saved["budget"]["charged"],
        gross=saved["usage"]["totalTokens"],
        seconds=saved["elapsedSeconds"],
    )
    dump(output / "result.json", result)
    print(row["id"], result["grade"]["kind"], result["tests"], flush=True)


def evaluate():
    """Follow saved sessions with bounded parallelism without restarting paid controllers."""
    import time

    pending = schedule()
    with ThreadPoolExecutor(2) as pool:
        jobs = []
        while pending:
            for row in pending.copy():
                folder = ROOT / row["id"]
                if (folder / "session/checkpoint.json").exists():
                    pending.remove(row)
                    if not (folder / "result.json").exists():
                        jobs.append(pool.submit(assess, row))
            if pending:
                time.sleep(6)
        for job in jobs:
            job.result()


def phase(grade):
    """Preserve generic setup errors except for an explicit migration subprocess timeout."""
    detail = grade.get("detail", "")
    if grade["kind"] == "setup" and "'--migrate']' timed out after " in detail:
        return "migration-timeout"
    return grade["kind"]


def summarize(row, control, *, root=ROOT):
    """Reject stale submissions and expose metrics without private code or provider transcripts."""
    run = root / row["id"]
    saved = read_json(run / "result.json")
    if any(saved[key] != value for key, value in row.items()):
        raise ValueError("Slot mismatch")
    patch = run / "evidence/submission.patch"
    if sha(patch) != saved["patch"] or saved["before"] != control["size"]:
        raise ValueError("Submission or starter changed")
    evidence = run / "evidence"
    dispatch = read_json(evidence / "dispatch.json")
    if (
        dispatch["authorImage"] != control["control"]["image"]
        or dispatch["databaseSha256"] != control["control"]["database"]
        or dispatch["source"] != t.files(root / row["arm"] / "starter")
        or control["instructions"] not in dispatch["packet"]
    ):
        raise ValueError("Unexpected dispatch")
    grade = saved["grade"]
    if (
        grade != read_json(evidence / "grade.json")
        or saved["tests"] != read_json(evidence / "tests.json")["kind"]
    ):
        raise ValueError("Grades differ from the replay evidence")
    changes = patch.read_text().splitlines()
    checks = grade.get("checks", [])
    if grade["kind"] == "passed" and checks != control["checks"]:
        raise ValueError("Missing observations")
    session = read_json(run / "evidence/session.json")
    usage = session["usage"]
    uncached = usage["inputTokens"] - usage["cachedInputTokens"]
    if saved["gross"] != usage["totalTokens"] or saved["stop"] != session["stop"]:
        raise ValueError("Inconsistent controller result")
    if saved["charged"] != uncached + usage["outputTokens"]:
        raise ValueError("Inconsistent token charge")
    return {
        "arm": row["arm"],
        "repeat": row["repeat"],
        "stop": saved["stop"],
        "grade": phase(grade),
        "failed": grade.get("assertion", ""),
        "checks": len(checks),
        "tests": saved["tests"],
        "testPatch": any(line.startswith("+++ b/tests/") for line in changes),
        "submission": "+++ b/SUBMISSION.md" in changes,
        "charged": saved["charged"],
        "gross": saved["gross"],
        "uncached": uncached,
        "output": usage["outputTokens"],
        "seconds": saved["seconds"],
        "production": saved["after"]["production"] - saved["before"]["production"],
        "testLines": saved["after"]["tests"] - saved["before"]["tests"],
        "patch": saved["patch"],
    }


def report():
    """Publish only complete panels, in dispatch order, after verifying frozen inputs."""
    plan = read_json(HERE / "freeze.json")
    if plan != pins():
        raise ValueError("Input drift")
    rows = [summarize(row, plan["arms"][row["arm"]]) for row in plan["schedule"]]
    destination = HERE.parents[1] / "campaigns/pack-extension-01"
    destination.mkdir(parents=True, exist_ok=True)
    dump(destination / "cohesive-inputs.json", t.files(ROOT / "cohesive/starter"))
    with (destination / "trials.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        dump(HERE / "freeze.json", pins())
        for arm in ARMS:
            folder = ROOT / arm
            dump(folder / "checkpoint.json", {"databaseSha256": sha(folder / "database.dump")})
    elif action == "report":
        report()
    elif action == "grade":
        evaluate()
    elif action == "run":
        asyncio.run(run_all())
    else:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map({"freeze": freeze, "prepare": prepare, "control": control}[action], ARMS))
