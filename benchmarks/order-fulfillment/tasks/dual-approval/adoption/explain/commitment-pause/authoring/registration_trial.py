"""Stage the #355 repeat with host registration and command preparation in the development path."""
import argparse
import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from agent_calibration import controller, rpc
from author_database import empty_database, IMAGE as POSTGRES
from author_session import cli_mounts, observe
from budget import CALIBRATION
from freeze_session import freeze
from grade_release import compiled_host, command
from participant import files
from repeat import ORDER, reader, reconstruct, verify_original
from study import EXEC, IMAGE, MODEL
from verify_membership import query
from verify_pause import CHECKPOINT, CLEAN, checked, grade

from cohesive_evals.evidence import dump, read_json, sha
from controls import DEFECTS, PROJECT, plant
from mounts import extract_tool
from prepare import FOLDER, refresh
from registration_replay import ORIGINAL, SDK
from sdk_release import relock
from stage_sdk import change_sdk
from trial import HERE, apply, qualification, ticket, tool_digest

DATA = FOLDER / "registration-trial"


def stage(prior, feed, root):
    """Upgrade only the verified #355 starter and apply reviewed host wiring before refreshing."""
    old = read_json(ORIGINAL / "pins.json")
    for name, key in (("starter", "starter"), ("cli", "digest")):
        if tool_digest(prior / name) != old[key]:
            raise ValueError(f"Wrong #355 {name}")
    app = root / "starter"
    shutil.copytree(prior / "starter", app)
    change_sdk(app, feed, SDK)
    project = app / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(SDK["previous"], SDK["revision"][:8]))
    relock(app, "Development")
    apply(app, DATA / "starter.patch")
    cli = root / "cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    shutil.copy(prior / "cli/cohesive", cli)
    for target in (app, cli):
        shutil.copyfile(feed / "dependency-manifest.json", target / "dependency-manifest.json")
    refresh(app, cli)
    reference = root / "reference"
    shutil.copytree(app, reference)
    # The delivery command moved to a factory and registration is now inside BuildAsync.
    subprocess.run(["git", "apply", "--no-index", f"--exclude={PROJECT}/Program.cs",
                    f"--exclude={PROJECT}/FulfillmentStorage.cs", HERE / "reference.patch"],
                   cwd=reference, check=True)
    apply(reference, DATA / "reference-host.patch")
    controls(root, reference)


def controls(root, reference):
    """Preserve all six faults, indenting only the multiline hook now inside host construction."""
    for name, fault in DEFECTS.items():
        target = root / "controls" / name / "app"
        shutil.copytree(reference, target)
        if name == "stop-delivery":
            (file, before, after), *rest = fault.edits
            hook = (file, before.replace("\n", "\n    "), after.replace("\n", "\n    "))
            fault = fault._replace(edits=(hook, *rest))
        plant(target / PROJECT, fault)


# This connection cannot read a grading fixture, execute a migration or create temporary tables.
VALIDATION = ("Host=127.0.0.1;Port=5432;Database=orders;Username=validator;"
              "Password=empty-fixture;Options=-c default_transaction_read_only=on")
VARIABLE = "ConnectionStrings__Validation"


@contextmanager
def sandbox(container):
    """Expose a fresh, empty validation catalog with a restricted login for exactly one turn."""
    with empty_database(container, isolated_admin=True) as database:
        query(database, """
            CREATE ROLE validator LOGIN PASSWORD 'empty-fixture';
            REVOKE CREATE, TEMPORARY ON DATABASE orders FROM PUBLIC;
            REVOKE CREATE ON SCHEMA public FROM PUBLIC;
            ALTER ROLE validator SET default_transaction_read_only = on;
        """)
        privileges = query(database, """
            SELECT has_database_privilege('validator','orders','create')
                OR has_database_privilege('validator','orders','temporary')
                OR has_schema_privilege('validator','public','create')
                OR EXISTS (SELECT FROM pg_tables WHERE schemaname='public');
        """)
        if privileges != "f":
            raise RuntimeError("Validation database is writable or pre-populated")
        yield database


def smoke(root):
    """Check the real starter and an isolated positional-command defect through export with no CLI."""
    with compiled_host(root / "starter", environment={VARIABLE: VALIDATION}, image=IMAGE) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stderr[-500:] + build.stdout[-500:])
        with sandbox(host):
            clean = export(host, 0)
            command(host, "sed", "-i",
                    's/return command;/command.CommandText += " SELECT $1;"; command.Parameters.AddWithValue(1); return command;/',
                    f"{PROJECT}/FulfillmentStorage.cs")
            broken = export(host, 1)
            if broken[-1]["code"] != "postgres.migration.42601":
                raise RuntimeError(broken)
            return dict(clean=clean, broken=broken)


def export(host, expected):
    """Require one structured service report and the expected exit, including the database step."""
    run = command(host, "dotnet", "run", "--project", "Development", "--", "/tmp/work", check=False)
    prefix = "cohesive.check/v1 "
    reports = [json.loads(line[len(prefix):]) for line in run.stdout.splitlines() if line.startswith(prefix)]
    if len(reports) != 1 or run.returncode != expected or reports[0][-1]["name"] != "delivery-schema":
        raise RuntimeError((run.stdout + run.stderr)[-1000:])
    return reports[0]


def assignment(args):
    """Require the previous task and gates, explicit starter delta and paired fresh CLI."""
    fixed = verify_original()
    old = read_json(ORIGINAL / "pins.json")
    if any(old[key] != value for key, value in fixed.items()):
        raise ValueError("Assignment differs from #355")
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    if tool_digest(args.previous) != CLEAN or tool_digest(args.prior / "starter") != old["starter"]:
        raise ValueError("Checkpoint drift")
    for name, digest in old["hashes"].items():
        checked(FOLDER / name, digest)
    starter = args.root / "starter"
    cli = args.root / "cli"
    digest = tool_digest(cli)
    cli_mounts("cohesive", cli, digest)
    for tree in (starter, cli):
        checked(tree / "dependency-manifest.json", SDK["manifest"])
    with TemporaryDirectory() as scratch:
        expected = Path(scratch) / "expected"
        shutil.copytree(args.prior / "starter", expected)
        apply(expected, DATA / "starter.patch")
        before, after = files(expected), files(starter)
        for path in before.keys() | after.keys():
            if before.get(path) == after.get(path):
                continue
            if path.startswith("packages/Cohesive.") or path in ("dependency-manifest.json", "artifacts/development.json"):
                continue
            if path.endswith("/packages.lock.json") and path in before and path in after:
                continue
            if path.endswith(".csproj") and (expected / path).read_text().replace(
                    SDK["previous"], SDK["revision"][:8]) == (starter / path).read_text():
                continue
            raise ValueError(f"Unplanned starter edit to {path}")
    gates = qualification(args.root, args.previous)
    for name, fault in gates["controls"].items():
        original = old["qualification"]["controls"][name]
        if any(fault[k] != original[k] for k in ("scenario", "assertion", "expected")):
            raise ValueError(f"Fault changed for {name}")
    probe = read_json(DATA / "smoke.json")
    if (probe["broken"][-1]["code"] != "postgres.migration.42601"
            or any(c["status"] != "passed" for c in probe["clean"])):
        raise ValueError("Migration validation failed qualification")
    inputs = ("registration_trial.py", "registration-trial/starter.patch", "registration-trial/protocol.md",
              "registration-trial/reference-host.patch", "registration-trial/smoke.json",
              "export-preflight/pins.json", "export-preflight/results.json", "export-preflight/registration/sdk.json",
              "../../../../../driver/author_database.py")
    return dict(**fixed, sdk=SDK, postgres=POSTGRES, starter=tool_digest(starter), digest=digest,
                hashes={name: sha(FOLDER / name) for name in inputs}, qualification=gates)


async def start(root, binary, pins):
    """Use the original controller and meter, starting the empty database before the turn clock."""
    (root / "sessions").mkdir()
    source = root / "starter"
    for slot in ORDER:
        if tool_digest(source) != pins["starter"]:
            raise ValueError("Starter changed between turns")
        digest = reader(slot, pins)
        mounts = cli_mounts("cohesive", root / "cli", digest) if digest else []
        session = root / "sessions" / slot
        work = session / "work"
        shutil.copytree(source, work)
        dump(session / "dispatch.json", dict(source=files(work), prompt=ticket(), model=MODEL,
                                            image=IMAGE, reader=digest))
        extra = [*mounts, "-e", f"{VARIABLE}={VALIDATION}"]
        async with controller(work, binary, MODEL, None, writable=True, extra_args=extra,
                              image=IMAGE) as (app, container, thread, env, exposed):
            with sandbox(container):
                clock = asyncio.get_running_loop().time()
                turn = await rpc(app, 5, "turn/start", dict(threadId=thread, environments=env,
                    sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
                    input=[dict(type="text", text=ticket(), text_elements=[])]))
                result = await observe(app, thread, turn["turn"]["id"], session, clock, CALIBRATION)
        dump(session / "session.json", dict(result, tools=exposed))
        if result["stop"] not in ("completed", "wall-budget", "token-budget"):
            raise RuntimeError(f"Controller failed at {slot}")
        freeze(source, session, root / "frozen" / slot, source_only=True)
        print(slot, result["stop"], flush=True)


def main():
    """Gate fresh turns and first grades on the published assignment. Only start incurs model usage."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("stage", "smoke", "pin", "start", "grade"))
    for key in ("root", "prior", "archive", "previous", "binary"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--slot", choices=ORDER)
    args = parser.parse_args()
    if args.step == "stage":
        if not args.feed:
            parser.error("stage requires --feed")
        stage(args.prior, args.feed, args.root)
        return
    if args.step == "smoke":
        result = smoke(args.root)
        print(json.dumps(result))
        return
    pins = assignment(args)
    path = DATA / "pins.json"
    if args.step == "pin":
        if path.exists():
            raise FileExistsError(path)
        dump(path, pins)
    elif read_json(path) != pins:
        raise ValueError("Pinned assignment changed")
    elif args.step == "start":
        asyncio.run(start(args.root, args.binary, pins))
    elif args.slot:
        output = args.root / "grades" / args.slot
        if output.exists():
            raise FileExistsError(output)
        grade(reconstruct(args.root, args.slot, pins), args.archive, args.previous, output, None)
    else:
        parser.error("grade requires --slot")


if __name__ == "__main__":
    main()
