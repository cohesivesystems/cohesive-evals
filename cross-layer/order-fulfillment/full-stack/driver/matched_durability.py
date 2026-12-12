"""Run a new, equally metered G0 native authoring rehearsal across all five conditions."""
import argparse
import asyncio
from dataclasses import replace
from functools import partial
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from author_database import carried_database, seed_for
from author_typescript import ARMS, CALIBRATION, ROOT, assess, author, files, read_json, record, sha
from grade_release import DOTNET, command, compiled_host
from native_typescript import PILOT, stage_inputs, task
from participant import PROJECT, SDK, stage_packages
from cohesive_evals.runtime import durable_task_scheduler

DURABLE = PILOT.parent
DOTNET_ARMS = ("conventional", "cohesive")
POLICY = replace(CALIBRATION, limit=100_000)
RETENTION = DURABLE / "retention-01"
SCHEDULER = read_json(DURABLE / "dependency-manifest.json")["schedulerImage"]


def dotnet_inputs(arm, work, *, retention=False):
    """Stage the pilot dependency pins, optionally replacing just the durable adapter."""
    base = ROOT / "conditions" / arm
    work.mkdir(parents=True)
    for filename in ("global.json", "Directory.Build.props", "CONTRACT.md", "schemas.json"):
        shutil.copyfile(base / filename, work / filename)
    shutil.copytree(base / "src", work / "src", ignore=shutil.ignore_patterns("bin", "obj"))
    project = work / PROJECT
    csproj = "Fulfillment.Application.csproj"
    if arm == "cohesive":
        subprocess.run(["git", "apply", f"--include={PROJECT}/{csproj}", f"--include={PROJECT}/packages.lock.json",
                        str(DURABLE / "pilot/cohesive/baseline.patch")], cwd=work, check=True)
    else:
        reference = DURABLE / "reference/conventional"
        shutil.copyfile(reference / (csproj + ".overlay"), project / csproj)
        shutil.copyfile(reference / "packages.lock.json", project / "packages.lock.json")
    pinned = base / "packages"
    if retention:
        pinned = RETENTION
        subprocess.run(["git", "apply", str(pinned / "adapter.patch")], cwd=work, check=True)
    feed = work / "packages"
    feed.mkdir()
    stage_packages(project / "packages.lock.json", pinned, Path.home() / ".nuget/packages", feed)
    (work / "NuGet.config").write_text(
        '<configuration><packageSources><clear/><add key="offline" value="packages"/>'
        '</packageSources></configuration>\n')


def dotnet_stage(arm, output, *, retention=False):
    """Require a cold locked build and export a blank database for the original G0 seed CLI."""
    work = output / "trees" / arm / "work"
    dotnet_inputs(arm, work, retention=retention)
    stage = output / "stage"
    folder = stage / "evidence" / arm
    folder.mkdir(parents=True)
    archive = folder / "database.dump"
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError((build.stdout + build.stderr)[:1800])
        with carried_database(host, *seed_for("conventional")) as db, archive.open("xb") as stream:
            subprocess.run(["docker", "exec", db, "pg_dump", "-U", "postgres", "-Fc", "postgres"],
                           stdout=stream, check=True)
    record(folder / "checkpoint.json", dict(source=files(work), databaseSha256=sha(archive), schedulerImage=SCHEDULER))
    return stage


def expose_guides(output, *, retention=False):
    """Expose all pinned Cohesive package READMEs, rejecting any drift in the original inputs."""
    work = output / "trees/cohesive/work"
    seed = output / "stage/evidence/cohesive"
    baseline = read_json(DURABLE / "matched-01/cohesive/dispatch.json")
    original = DURABLE / "discovery-01/empty.dump"
    expected = baseline["source"]
    if retention:
        # The trial updates one package, its project reference and the restore lock.
        previous, = (key for key in expected if key.startswith("packages/Cohesive.Adapters.DurableTask."))
        del expected[previous]
        expected.update(read_json(RETENTION / "source.json"))
    if files(work) != expected or sha(original) != baseline["databaseSha256"]:
        raise ValueError("The discovery trial requires the original matched inputs")
    docs = work / "docs"
    docs.mkdir()
    for package in sorted((work / "packages").glob("Cohesive*.nupkg")):
        with zipfile.ZipFile(package) as archive:
            (docs / (package.stem + ".md")).write_bytes(archive.read("README.md"))
    shutil.copyfile(original, seed / "database.dump")
    record(seed / "checkpoint.json", dict(source=files(work), databaseSha256=sha(original), schedulerImage=SCHEDULER))


def packet(arm):
    """Prescribe the engine while retaining the same public guarantees and failure boundaries."""
    if arm in ARMS:
        return task(arm)
    integration = ("the native Cohesive Durable Task process interpreter and accepted process APIs"
                   if arm == "cohesive" else "a conventional Durable Task orchestrator and activities")
    source = task("effect")
    return source[:source.index("Use Effect Workflow")] + f"""Use {integration} with Microsoft Durable Task 1.25.0.
The local scheduler connection string is in ConnectionStrings__Scheduler and survives host kills.
Keep the existing --seed command on a fresh database with FULFILLMENT_SETUP=1. Initialize schema
automatically. The database provided for authoring is empty. Run the API and worker together via the
existing Fulfillment.Application entry point. The offline feed contains the application dependencies.
""" + source[source.index("The prescribed engine"):]


def dotnet_grade(work, image, *, tests, arm, stage):
    """Use the shared crash oracle on clean PostgreSQL and scheduler instances for every case."""
    import recovery

    folder = stage / "evidence" / arm
    digest = read_json(folder / "checkpoint.json")["databaseSha256"]
    env = dict(ConnectionStrings__Scheduler="Endpoint=http://127.0.0.1:8080;TaskHub=default;Authentication=None")
    records = []
    with compiled_host(work, image=image, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-3200:])
        if tests:
            project = Path("tests/Fulfillment.RecoveryTests/Fulfillment.RecoveryTests.csproj")
            if not (work / project).is_file():
                return dict(kind="ungraded", detail="No Fulfillment.RecoveryTests project in submission")
            with (carried_database(host, folder / "database.dump", digest),
                  durable_task_scheduler(SCHEDULER, participant=host)):
                result = command(host, "dotnet", "run", "--project", str(project), "--",
                                 "/tmp/work/" + DOTNET.program[1], check=False, timeout=300)
                return dict(kind="passed" if not result.returncode else "failed", exitCode=result.returncode,
                            output=(result.stdout + result.stderr)[-4000:])
        for point in [*recovery.protocol.POINTS, "capacity"]:
            observation = dict(dotnet=arm, point=point)
            with (carried_database(host, folder / "database.dump", digest) as db,
                  durable_task_scheduler(SCHEDULER, participant=host)):
                seed = dict(orders=[dict(id=key, status="Submitted" if key == "a" and point == "after-release"
                                         else "Draft") for key in ("a", "b", "c", "untouched")],
                            inventory=[dict(sku="stock", available=5), dict(sku="untouched", available=9)],
                            reservations=[])
                command(host, "sh", "-ec", 'echo "$1" >/tmp/seed.json', "seed", json.dumps(seed))
                seeded = command(host, "env", "FULFILLMENT_SETUP=1", *DOTNET.program,
                                 "--seed", "/tmp/seed.json", check=False)
                if seeded.returncode:
                    return dict(kind="seed", cases=records, point=point, detail=(seeded.stdout + seeded.stderr)[-2000:])
                try:
                    if point == "capacity":
                        recovery.capacity(host, observation, base=DOTNET)
                    else:
                        recovery.scenario(host, db, observation, base=DOTNET)
                    observation["kind"] = "passed"
                except AssertionError as error:
                    observation.update(kind="behavior", detail=str(error))
                except RuntimeError as error:
                    if not str(error).startswith("Host readiness failed"):
                        raise
                    return dict(kind="startup", point=point, cases=records, detail=str(error))
                except subprocess.SubprocessError as error:
                    return dict(kind="setup", point=point, cases=records, detail=str(error)[:500])
            print(point, observation["kind"], observation.get("detail", ""), flush=True)
            records.append(observation)
    return dict(kind="passed" if all(r["kind"] == "passed" for r in records) else "behavior", cases=records)


def evaluate(arm, output, destination, temporal_image, binary):
    """Reconstruct and meter the frozen turn, keeping test outcomes separate from protocol grades."""
    sys.path.insert(0, str(PILOT))
    from recovery import grade

    stage = output / "stage"
    dispatch = read_json(output / "session/dispatch.json")
    if (not dispatch["packet"].startswith(POLICY.prompt(packet(arm))) or dispatch["tokens"] != POLICY.limit
            or dispatch.get("temporalImage") != temporal_image):
        raise ValueError("Wrong task or budget")
    if arm in ARMS and sha(binary) != dispatch["execServerSha256"]:
        raise ValueError("Exec server differs from dispatch")
    dotnet = arm in DOTNET_ARMS
    grader = (partial(dotnet_grade, arm=arm, stage=stage) if dotnet else
              partial(grade, temporal_image=temporal_image, native=True))
    assess(arm, output, destination, stage=stage, grader=grader, policy=POLICY, sdk=SDK if dotnet else None)


def main():
    """Stage one condition in an unused directory and run a single metered turn."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=[*ARMS, *DOTNET_ARMS])
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--temporal-image")
    parser.add_argument("--package-guides", action="store_true", help="Cohesive guide discovery diagnostic")
    parser.add_argument("--service-retention", action="store_true", help="Replay with the bounded service adapter")
    parser.add_argument("--grade-to", type=Path, help="Grade an existing frozen turn instead of dispatching")
    args = parser.parse_args()
    arm = args.arm
    output = args.output.resolve()
    if bool(args.temporal_image) != (arm == "conventional-typescript"):
        parser.error("Only the Temporal condition requires --temporal-image")
    if args.package_guides and arm != "cohesive":
        parser.error("Package guide replay requires the matched Cohesive fixture")
    if args.service_retention and not args.package_guides:
        parser.error("Service retention replay requires --package-guides")
    if args.grade_to:
        if arm == "cohesive":
            source = read_json(output / "stage/evidence/cohesive/checkpoint.json")["source"]
            package, = read_json(RETENTION / "dependency-manifest.json")["packages"]
            if (f"packages/{package['file']}" in source) != args.service_retention:
                parser.error("Use the original adapter option for grading")
            if any(name.startswith("docs/") for name in source) != args.package_guides:
                parser.error("Use the same package guide option for grading and authoring")
        evaluate(arm, output, args.grade_to.resolve(), args.temporal_image, args.binary)
        return
    if arm in ARMS:
        stage, image = stage_inputs(arm, output, args.temporal_image)
    else:
        stage = dotnet_stage(arm, output, retention=args.service_retention)
        if args.package_guides:
            expose_guides(output, retention=args.service_retention)
        image = None
    (stage / "task.md").write_text(packet(arm))
    asyncio.run(author(arm, output / "trees", args.binary.resolve(), output / "session",
                       None, None, stage=stage, policy=POLICY, node_image=image))


if __name__ == "__main__":
    main()
