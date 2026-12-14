"""Run a new, equally metered G0 native authoring rehearsal across all six conditions."""
import argparse
import asyncio
from dataclasses import replace
from functools import partial
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from author_session import output_policy, temporal_service
from author_database import carried_database, seed_for
from author_typescript import ARMS, CALIBRATION, ROOT, assess, author, files, read_json, record, sha
from grade_release import DLL, DOTNET, command, compiled_host
from native_typescript import PILOT, stage_inputs, task
from participant import PROJECT, SDK, stage_packages
from cohesive_evals.runtime import durable_task_scheduler

DURABLE = PILOT.parent
DURABLE_TASK_ARMS = ("conventional", "cohesive")
TEMPORAL_NET = "temporal-dotnet"
HUB = "Endpoint=http://127.0.0.1:8080;TaskHub=default;Authentication=None"
DOTNET_ARMS = (*DURABLE_TASK_ARMS, TEMPORAL_NET)
TEMPORAL_IMAGE = read_json(DURABLE / "matched-01/conventional-typescript/dispatch.json")["temporalImage"]
POLICY = replace(CALIBRATION, limit=100_000)
EXAMPLE = DURABLE / "example-01/DURABLE-EXAMPLE"
POLICIES = DURABLE / "example-02"
STORAGE = DURABLE / "shared-stock-02"
CONCURRENCY = DURABLE / "concurrency-01"
EFFICIENCY = DURABLE / "concurrency-07"
RECOVERY_HOST = DURABLE / "concurrency-08/Program.cs"
EFFICIENCY_ARMS = {"trusted": (), "compact": ("compact",), "bounded": ("bounded",),
                   "combined": ("compact", "bounded")}
TRUSTED = DURABLE / "concurrency-06"
FACTORIAL = DURABLE / "concurrency-05"
CONFIGURATIONS = {"control": (), "discovery": ("discovery",), "scaffold": ("scaffold",),
                  "both": ("discovery", "scaffold")}
RETENTION = DURABLE / "retention-01"
CORE_REPLAY = DURABLE / "observer-01/replay"
SCHEDULER = read_json(DURABLE / "dependency-manifest.json")["schedulerImage"]


def dotnet_inputs(arm, work, *, retention=False):
    """Stage the pilot dependency pins, optionally replacing just the durable adapter."""
    base = ROOT / "conditions" / ("conventional" if arm == TEMPORAL_NET else arm)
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
        reference = DURABLE / "reference" / arm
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


def apply_fixed_core(work):
    """Pin the corrected core in a disposable tree before building or exposing package guides."""
    subprocess.run(["git", "apply", "--include=src/*", str(CORE_REPLAY / "core.patch")],
                   cwd=work, check=True)
    package, = CORE_REPLAY.glob("Cohesive.0.*.nupkg")
    shutil.copyfile(package, work / "packages" / package.name)


def apply_policies(work):
    """Pin the published ASP.NET backport and update the production lock in a disposable tree."""
    package, = read_json(POLICIES / "dependency-manifest.json")["packages"]
    if sha(POLICIES / package["file"]) != package["sha256"]:
        raise ValueError("Unexpected policy adapter bytes")
    subprocess.run(["git", "apply", "--include=src/*", str(POLICIES / "adapter.patch")],
                   cwd=work, check=True)
    shutil.copyfile(POLICIES / package["file"], work / "packages" / package["file"])


def install_storage(work):
    """Pin the published Storage build after verifying its published digest."""
    manifest = read_json(STORAGE / "dependency-manifest.json")
    package, = manifest["packages"]
    source = STORAGE / package["file"]
    if sha(source) != package["sha256"]:
        raise ValueError("Storage package digest mismatch")
    shutil.copyfile(source, work / "packages" / source.name)
    overlay = STORAGE / "storage.patch"
    subprocess.run(["git", "apply", "--include=src/*", str(overlay)], cwd=work, check=True)
    return dict(storage=manifest, storagePatchSha256=sha(overlay))


def dotnet_stage(arm, output, *, retention=False, observer=False, fixed_core=False, policies=False, concurrency=False):
    """Require a cold locked build and export a blank database for the original G0 seed CLI."""
    work = output / "trees" / arm / "work"
    dotnet_inputs(arm, work, retention=retention)
    if observer:
        subprocess.run(["git", "apply", str(DURABLE / "observer-01/entry.patch")], cwd=work, check=True)
    if fixed_core:
        # Remove the superseded package from this freshly generated author feed.
        previous, = (work / "packages").glob("Cohesive.0.*.nupkg")
        apply_fixed_core(work)
        previous.unlink()
    if policies:
        previous, = (work / "packages").glob("Cohesive.Adapters.AspNet.*.nupkg")
        apply_policies(work)
        previous.unlink()
    if concurrency:
        previous, = (work / "packages").glob("Cohesive.Storage.*.nupkg")
        install_storage(work)
        previous.unlink()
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
    engine = dict(temporalImage=TEMPORAL_IMAGE) if arm == TEMPORAL_NET else dict(schedulerImage=SCHEDULER)
    record(folder / "checkpoint.json", dict(source=files(work), databaseSha256=sha(archive), **engine))
    return stage


def expose_guides(output, *, retention=False, observer=False, fixed_core=False, example=False, policies=False, concurrency=False):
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
    if observer:
        expected.update(read_json(DURABLE / "observer-01/source.json"))
    if fixed_core:
        previous, = (key for key in expected if key.startswith("packages/Cohesive.0."))
        del expected[previous]
        expected.update(read_json(DURABLE / "observer-02/source.json"))
    if policies:
        previous, = (key for key in expected if key.startswith("packages/Cohesive.Adapters.AspNet."))
        del expected[previous]
        expected.update(read_json(POLICIES / "source.json"))
    if concurrency:
        previous, = (key for key in expected if key.startswith("packages/Cohesive.Storage."))
        del expected[previous]
        expected.update(read_json(CONCURRENCY / "source.json"))
    if files(work) != expected or sha(original) != baseline["databaseSha256"]:
        raise ValueError("The discovery trial requires the original matched inputs")
    docs = work / "docs"
    docs.mkdir()
    for package in sorted((work / "packages").glob("Cohesive*.nupkg")):
        with zipfile.ZipFile(package) as archive:
            (docs / (package.stem + ".md")).write_bytes(archive.read("README.md"))
    if example:
        sample = POLICIES / EXAMPLE.name if policies else EXAMPLE
        (work / EXAMPLE.name).mkdir()
        for filename in ("Echo.csproj", "Program.cs"):
            shutil.copyfile(sample / filename, work / EXAMPLE.name / filename)
    shutil.copyfile(original, seed / "database.dump")
    record(seed / "checkpoint.json", dict(source=files(work), databaseSha256=sha(original), schedulerImage=SCHEDULER))


def trusted_inputs(work):
    """Upgrade only the pinned ASP.NET adapter and replace the discovery files in a fresh tree."""
    package, = read_json(TRUSTED / "dependency-manifest.json")["packages"]
    path = TRUSTED / package["file"]
    if sha(path) != package["sha256"]:
        raise ValueError("Unexpected trusted caller adapter bytes")
    prior, = (work / "packages").glob("Cohesive.Adapters.AspNet.*.nupkg")
    prior.unlink()
    shutil.copyfile(path, work / "packages" / path.name)
    guide = work / "docs" / (prior.stem + ".md")
    if guide.exists():
        guide.unlink()
        with zipfile.ZipFile(path) as archive:
            (guide.parent / (path.stem + ".md")).write_bytes(archive.read("README.md"))
    subprocess.run(["git", "apply", str(TRUSTED / "adapter.patch")], cwd=work, check=True)
    shutil.copytree(TRUSTED / EXAMPLE.name, work / EXAMPLE.name, dirs_exist_ok=True)
    for name in ("SDK-INDEX.md", "brief.sh"):
        shutil.copyfile(TRUSTED / name, work / name)


def compact_inputs(work):
    """Replace the expanded guide copies and index while retaining all original package bytes."""
    if set(files(EFFICIENCY / "inputs/compact")) != {"SDK-INDEX.md", "docs/AcceptedProcesses.md"}:
        raise ValueError("Unexpected compact guide inputs")
    docs = work / "docs"
    for guide in docs.glob("Cohesive.*.md"):
        guide.unlink()
    shutil.copytree(EFFICIENCY / "inputs/compact", work, dirs_exist_ok=True)


def observer_lock(source):
    """Use the observer lock corresponding to the immutable authoring inputs."""
    if configuration_for(source) in EFFICIENCY_ARMS:
        return TRUSTED / "observer.patch"
    return STORAGE / "storage.patch" if fixture_flags(source)["concurrency"] else None


def supplement(output, configuration):
    """Stage a selected experiment after baseline checks and record its actual author tree."""
    work = output / "trees/cohesive/work"
    checkpoint = output / "stage/evidence/cohesive/checkpoint.json"
    metadata = read_json(checkpoint)
    if files(work) != metadata["source"]:
        raise ValueError("Changed starter before applying experiment")
    factors = () if configuration in EFFICIENCY_ARMS else CONFIGURATIONS[configuration]
    if configuration in EFFICIENCY_ARMS:
        trusted_inputs(work)
        if files(work) != read_json(TRUSTED / "smoke.json")["source"]:
            raise ValueError("Trusted fixture differs from the tested inputs")
        if "compact" in EFFICIENCY_ARMS[configuration]:
            compact_inputs(work)
        if "bounded" in EFFICIENCY_ARMS[configuration]:
            metadata["shellOutput"] = output_policy()
    for factor in factors:
        root = FACTORIAL / "inputs" / factor
        for name in files(root):
            target = work / name
            if target.exists():
                raise ValueError(f"Factor overwrites an existing input: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, target)
    metadata["source"] = files(work)
    record(checkpoint, metadata)


def configuration_for(source):
    """Identify experimental additions by their public entry points for offline restoration."""
    if "brief.sh" in source and f"{EXAMPLE.name}/Recovery.cs" in source:
        package, = read_json(TRUSTED / "dependency-manifest.json")["packages"]
        if source.get("packages/" + package["file"]) != package["sha256"]:
            raise ValueError("Trusted caller package mismatch")
        return "compact" if "docs/AcceptedProcesses.md" in source else "trusted"
    discovery = "SDK-INDEX.md" in source
    scaffold = str(TEST_PROJECT) in source
    if discovery and scaffold:
        return "both"
    if discovery:
        return "discovery"
    return "scaffold" if scaffold else "control"


def observer_packet():
    """Replace participant hooks with the hidden native observer's integration contract."""
    source = packet("cohesive")
    start = source.index("Place post-effect hooks")
    source = source[:start] + source[source.index("Use the installed locked packages."):]
    return source[:source.index("Implement evaluator hooks.")] + """The evaluator supplies crash and failure injection outside your application. Do not implement hooks.
Keep FulfillmentApp.Run and its optional configureHost callback, called once after service registration
and before Build. The evaluator decorates the registered IAsyncProcessReferenceHost and observes the
local Durable Task scheduler worker. Preserve the existing business transition IDs and outcome types.
It can interrupt scheduler admission before and after commit, first activity dispatch, committed
business effects and native terminal completion. It can also fail the first reserve before its effect.
Your tests should run against the ordinary application without evaluator code.

""" + source[source.index("Add tests and explain"):]


def caller_packet():
    """Extend only the new Cohesive fixture with independently varied trusted caller grants."""
    return observer_packet().rstrip() + """

Caller contract v1 (supersedes the fixed caller for the separate authorization grade).
Keep the normal local identity for ordinary recovery. In a separate host the evaluator supplies
authenticated callers in the same local demo scope via the configureHost callback. Retain
AddRequestOperationContext and UseRequestOperationContext. A final IHttpOperationContextEnricher
sets the current caller and grants. HttpContext.User carries the same permission claims.
Never take grants from the request body. Require fulfillment.write for POST /fulfillment and
fulfillment.read for GET of a result. A writer may admit and replay but without read permission
cannot poll. A reader may poll another caller's operation in the same scope. Missing permission
must return 403 without disclosing a receipt or outcome or changing state, including on duplicates
and conflicts. Keep these rules after restart. Do not implement authentication or test tokens.
"""


def concurrency_packet(arm="cohesive"):
    """Give new authors the independent contention contract without changing archived tasks."""
    base = caller_packet() if arm == "cohesive" else packet(arm)
    return base.replace("sequential independent intents", "concurrent independent intents").rstrip() + """

Concurrency contract v1 (graded separately).
Handle up to six simultaneous admissions with different request IDs and distinct draft orders
sharing one SKU. Acknowledge each valid request, even when stock is scarce. Any serial ordering
is acceptable. Reserve and submit exactly once for each order that fits. Otherwise return the
retained HTTP 200 Rejected / InsufficientStock result and leave the order in Draft without a
reservation or debit. Never oversell or fail an order because of contention. These rules apply
across abrupt restarts after acknowledgment and after completion. Preserve every original receipt,
result and conflict response on replay.
"""


def packet(arm, *, legacy=False):
    """Use revised hooks for new authors while preserving exact historical prompts for replay."""
    original = original_packet(arm)
    if legacy:
        return original
    start = original.index("For EVAL_FAIL_POINT=before-reserve")
    end = original.index("A clean restart", start)
    revised = original[:start] + """Failure injection v2: when EVAL_FAIL_POINT=before-reserve, fail only the first reserve.
Create EVAL_FAIL_MARKER (file path) once and throw a terminal failure before the stock effect.
Retain that failure for retries of the same intent, including after restart. A different valid
order must succeed in the same process while the hook environment is still set. Test this before
restarting the host. """ + original[end:]
    if arm in ARMS:
        revised += """
For test API listeners, PostgreSQL occupies PGPORT (5432). """
        if arm == "conventional-typescript":
            revised += "Temporal occupies 7233. "
        revised += """Avoid fixed or PID-derived ports.
Bind the actual listener on loopback with PORT=0 and pass its assigned address to the test
parent (for example via Node IPC). Do not release a probe socket and assume the port stays free.
Keep the supplied PORT for normal application launches.
"""
    return revised


def original_packet(arm):
    """Prescribe the engine while retaining the same public guarantees and failure boundaries."""
    if arm in ARMS:
        return task(arm)
    integration = ("the native Cohesive Durable Task process interpreter and accepted process APIs"
                   if arm == "cohesive" else "a conventional Durable Task orchestrator and activities")
    source = task("effect")
    engine = (f"Use {integration} with Microsoft Durable Task 1.25.0.\n"
              "The local scheduler connection string is in ConnectionStrings__Scheduler and survives host kills.")
    if arm == TEMPORAL_NET:
        engine = ("Use Temporal .NET workflows and activities with Temporalio 1.23.0.\n"
                  "The local Temporal service is in TEMPORAL_ADDRESS with namespace default and survives host kills.")
    return source[:source.index("Use Effect Workflow")] + engine + """
Keep the existing --seed command on a fresh database with FULFILLMENT_SETUP=1. Initialize schema
automatically. The database provided for authoring is empty. Run the API and worker together via the
existing Fulfillment.Application entry point. The offline feed contains the application dependencies.
""" + source[source.index("The prescribed engine"):]


TEST_PROJECT = "tests/Fulfillment.RecoveryTests/Fulfillment.RecoveryTests.csproj"
TEST_BUILD = ("dotnet", "build", TEST_PROJECT, "-m:1")
TEST_RUN = ("dotnet", "run", "--no-build", "--project", TEST_PROJECT, "--")
TEST_TIMEOUT = 300
TEST_HEADER = "Recovery test contract v1"


def test_instructions(arm=None):
    """Describe the exact .NET commands and disposable services provided to the submitted suite."""
    engine = ("Temporal service in\nTEMPORAL_ADDRESS" if arm == TEMPORAL_NET
              else "Durable Task hub in\nConnectionStrings__Scheduler")
    return f"""

{TEST_HEADER}
Provide an executable .NET recovery test project at {TEST_PROJECT}.
The grader builds the production application first. From the workspace root it then runs
{' '.join(TEST_BUILD)}
{' '.join(TEST_RUN)} "$PWD/{DLL}"

Accept the absolute path to the built application DLL as the sole argument. Run your recovery
assertions by default. Start and stop the application yourself. The test process receives a fresh
empty PostgreSQL database in ConnectionStrings__Orders and a fresh {engine}. The evaluator does not seed data or inject faults in your suite.
Use the offline feed. Exit zero on success and nonzero on failure within {TEST_TIMEOUT} seconds.
"""


def legacy_test_packet(text, arm=None):
    """Recognize the pre-contract packet and reject unfamiliar test instructions before grading."""
    if "Recovery test contract " not in text:
        return True
    if test_instructions(arm) not in text:
        raise ValueError("Recovery test instructions differ from dispatch")
    return False


def dotnet_environment(arm):
    """Match the isolated author's service endpoint for all .NET evaluations."""
    if arm == TEMPORAL_NET:
        return dict(TEMPORAL_ADDRESS="127.0.0.1:7233")
    return dict(ConnectionStrings__Scheduler=HUB)


def dotnet_engine(host, arm):
    """Start a fresh service for this .NET condition in the participant network namespace."""
    if arm == TEMPORAL_NET:
        return temporal_service(host, TEMPORAL_IMAGE)
    return durable_task_scheduler(SCHEDULER, participant=host)


def run_recovery_tests(host, work, folder, digest, *, legacy=False, arm="conventional"):
    """Run the declared test entry point once, preserving the original command for old packets."""
    if not (work / TEST_PROJECT).is_file():
        return dict(kind="ungraded", detail="No Fulfillment.RecoveryTests project in submission")
    dll = "/tmp/work/" + DLL
    if legacy:
        args = ("dotnet", "run", "--project", TEST_PROJECT, "--", dll)
    else:
        try:
            build = command(host, *TEST_BUILD, check=False)
        except subprocess.TimeoutExpired as error:
            return dict(kind="timeout", phase="test-project", command=TEST_BUILD, seconds=error.timeout)
        if build.returncode:
            return dict(kind="build", phase="test-project", command=TEST_BUILD, exitCode=build.returncode,
                        output=(build.stdout + build.stderr)[-4000:])
        args = (*TEST_RUN, dll)
    with (carried_database(host, folder / "database.dump", digest),
          dotnet_engine(host, arm)):
        try:
            result = command(host, *args, check=False, timeout=TEST_TIMEOUT)
        except subprocess.TimeoutExpired:
            return dict(kind="timeout", command=args, seconds=TEST_TIMEOUT)
        return dict(kind="passed" if not result.returncode else "failed", command=args,
                    exitCode=result.returncode, output=(result.stdout + result.stderr)[-4000:])


OBSERVER_PROJECT = Path("tests/Fulfillment.TestHost")
OBSERVER_RUNTIME = replace(DOTNET, program=(
    "dotnet", f"{OBSERVER_PROJECT}/bin/Debug/net10.0/Fulfillment.TestHost.dll"))


def prepare_observer(root, *, core_replay=False, historical=False, policies=False):
    """Recreate the pilot observer with the updated test host lock and return its source hashes."""
    original = DURABLE / "pilot/cohesive/overlay" / OBSERVER_PROJECT
    target = root / OBSERVER_PROJECT
    target.mkdir(parents=True)
    for name in ("EffectHooks.cs", "SchedulerHooks.cs", "Program.cs", "Fulfillment.TestHost.csproj", "packages.lock.json"):
        shutil.copyfile(original / name, target / name)
    subprocess.run(["git", "apply", f"--include={OBSERVER_PROJECT}/packages.lock.json",
                    str(RETENTION / "guided.patch")], cwd=root, check=True)
    if core_replay:
        subprocess.run(["git", "apply", f"--include={OBSERVER_PROJECT}/packages.lock.json",
                        str(CORE_REPLAY / "core.patch")], cwd=root, check=True)
    if policies:
        subprocess.run(["git", "apply", "--include=tests/*", str(POLICIES / "adapter.patch")],
                       cwd=root, check=True)
    if not historical:
        subprocess.run(["git", "apply", "--unidiff-zero", str(DURABLE / "claude-01/observer.patch")],
                       cwd=root, check=True)
    return files(root)


def install_observer(host, *, core_replay=False, policies=False, entry=None, lock_patch=None,
                     type_replay=False, current_host=False):
    """Build the hidden host after a successful production build. Distinguish incompatible bindings."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        hashes = prepare_observer(root, core_replay=core_replay, policies=policies)
        if entry:
            # Dedicated diagnostics need only the caller-supplied entry point and locked project.
            for name in ("EffectHooks.cs", "SchedulerHooks.cs"):
                (root / OBSERVER_PROJECT / name).unlink()
            shutil.copyfile(entry, root / OBSERVER_PROJECT / "Program.cs")
        if lock_patch:
            subprocess.run(["git", "apply", f"--include={OBSERVER_PROJECT}/packages.lock.json",
                            str(lock_patch)], cwd=root, check=True)
        if current_host:
            if entry or type_replay:
                raise ValueError("Conflicting observer entry points")
            shutil.copyfile(RECOVERY_HOST, root / OBSERVER_PROJECT / "Program.cs")
        if type_replay:
            subprocess.run(["git", "apply", str(EFFICIENCY / "diagnostics/registration.patch")],
                           cwd=root, check=True)
        if entry or lock_patch or type_replay or current_host:
            hashes = files(root)
        command(host, "mkdir", "-p", "tests")
        command(host, "mkdir", str(OBSERVER_PROJECT))
        for name in hashes:
            # Stream through the unprivileged process into its writable tmpfs.
            subprocess.run(["docker", "exec", "-i", "-w", "/tmp/work", host, "sh", "-ec",
                            'cat > "$1"', "observer", name], input=(root / name).read_bytes(), check=True)
    build = command(host, "dotnet", "build", str(OBSERVER_PROJECT), "-m:1", "-p:RestoreLockedMode=true",
                    "--no-dependencies", check=False)
    if build.returncode:
        return dict(kind="unsupported", detail=(build.stdout + build.stderr)[-2400:], observer=hashes)
    production = DOTNET.program[1]
    linked = OBSERVER_PROJECT / "bin/Debug/net10.0/Fulfillment.Application.dll"
    digests = command(host, "sha256sum", production, str(linked)).stdout.splitlines()
    original, observed = (line.split()[0] for line in digests)
    if original != observed:
        return dict(kind="setup", detail="Observer linked a different application", observer=hashes)
    return dict(observer=hashes, applicationSha256=original)


def replay_observer(work, stage, *, core_replay=False, capacity_only=False):
    """Regrade a frozen application in a disposable tree, optionally pinning the duplicate replay fix."""
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "candidate"
        shutil.copytree(work, candidate)
        if core_replay:
            apply_fixed_core(candidate)
        return dotnet_grade(candidate, SDK, tests=False, arm="cohesive", stage=stage, observer=not capacity_only,
                            capacity_only=capacity_only, core_replay=core_replay)


def failure_snapshot(host, db, work, source):
    """Capture independent post-failure facts before teardown, preserving the behavioral verdict."""
    import recovery
    from native_history import durable_runs, verified_feed

    facts = {}
    try:
        facts["ledger"] = recovery.ledger(db, "cohesive")
        facts["runs"] = durable_runs(host, verified_feed(work, source), failures=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        # Diagnostic failure does not erase the original HTTP response or disclose logs.
        facts["collectionError"] = type(error).__name__
    return facts


def dotnet_grade(work, image, *, tests, arm, stage, observer=False, capacity_only=False, core_replay=False,
                 legacy_tests=False, policies=False, concurrency=False, replay_point=None,
                 type_replay=False, current_host=False, replay_delays=None):
    """Use the shared crash oracle on clean PostgreSQL and scheduler instances for every case."""
    import recovery

    folder = stage / "evidence" / arm
    digest = read_json(folder / "checkpoint.json")["databaseSha256"]
    env = dotnet_environment(arm)
    records = []
    with compiled_host(work, image=image, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-3200:])
        if tests:
            return run_recovery_tests(host, work, folder, digest, legacy=legacy_tests, arm=arm)
        evidence = {}
        if observer:
            lock = observer_lock(read_json(folder / "checkpoint.json")["source"]) if concurrency else None
            evidence = install_observer(host, core_replay=core_replay, policies=policies, lock_patch=lock,
                                        type_replay=type_replay, current_host=current_host)
        if "kind" in evidence:
            return evidence
        points = ["capacity"] if capacity_only else [*recovery.protocol.POINTS, "capacity"]
        if replay_point is not None:
            if replay_point not in points:
                raise ValueError("Unknown recovery checkpoint")
            # Only diagnostic replays supply a point. Reports reject partial graded schedules.
            points = [replay_point]
        if replay_delays is not None:
            if replay_point != "after-admission-commit" or not replay_delays:
                raise ValueError("Crash timing requires a diagnostic admission replay")
            points = [replay_point] * len(replay_delays)
        for index, point in enumerate(points):
            observation = dict(dotnet=arm, point=point)
            if replay_delays is not None:
                observation["delayMs"] = replay_delays[index]
            with (carried_database(host, folder / "database.dump", digest) as db,
                  dotnet_engine(host, arm)):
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
                        recovery.scenario(host, db, observation, base=DOTNET,
                                          instrumented=OBSERVER_RUNTIME if observer else None)
                    observation["kind"] = "passed"
                except recovery.UnobservedBoundary as error:
                    return dict(kind="unsupported", point=point, cases=records, detail=str(error), **evidence)
                except AssertionError as error:
                    observation.update(kind="behavior", detail=str(error))
                    if (current_host or replay_delays is not None) and point == "after-admission-commit":
                        source = read_json(folder / "checkpoint.json")["source"]
                        observation["afterFailure"] = failure_snapshot(host, db, work, source)
                except RuntimeError as error:
                    if not str(error).startswith("Host readiness failed"):
                        raise
                    if current_host and "InvalidOperationException: Unsupported recovery observer binding." in str(error):
                        return dict(kind="unsupported", point=point, cases=records, detail=str(error), **evidence)
                    return dict(kind="startup", point=point, cases=records, detail=str(error))
                except subprocess.SubprocessError as error:
                    return dict(kind="setup", point=point, cases=records, detail=str(error)[:500])
            print(point, observation["kind"], observation.get("detail", ""), flush=True)
            records.append(observation)
    return dict(kind="passed" if all(r["kind"] == "passed" for r in records) else "behavior", cases=records, **evidence)


def verify_matched_fixture(arm, dispatch, *, claude):
    """Require exact TypeScript baseline parity except the model, controller and Codex-only binary."""
    reference = read_json(DURABLE / "matched-01" / arm / "dispatch.json")
    if claude:
        del reference["execServerSha256"]
        reference["model"] = dispatch["model"]
    else:
        reference["execServerSha256"] = dispatch["execServerSha256"]
    reference["controller"] = dispatch["controller"]
    # The historical fixture includes the controller suffix after the budgeted task.
    old = POLICY.prompt(packet(arm, legacy=True))
    if not reference["packet"].startswith(old):
        raise ValueError("Unrecognized historical task")
    if dispatch["packet"] != reference["packet"]:
        current = concurrency_packet(arm)
        task_text = current if dispatch["packet"].startswith(POLICY.prompt(current)) else packet(arm)
        reference["packet"] = POLICY.prompt(task_text) + reference["packet"][len(old):]
    if dispatch != reference:
        raise ValueError("Inputs differ from matched TypeScript baseline")


def evaluate(arm, output, destination, temporal_image, binary, *, observer=False, fixed_core=False, matched_image=False, policies=False):
    """Reconstruct and meter the frozen turn, keeping test outcomes separate from protocol grades."""
    sys.path.insert(0, str(PILOT))
    from recovery import grade
    from native_history import audit

    stage = output / "stage"
    dispatch = read_json(output / "session/dispatch.json")
    if binary == Path("claude"):
        from cohesive_evals.harness import claude as claude_author

        if (dispatch["controller"], dispatch["model"]) != (claude_author.VERSION, claude_author.MODEL):
            raise ValueError("Claude controller or model differs from the pilot")
    elif dispatch["controller"].endswith("(Claude Code)"):
        raise ValueError("Use claude to grade a Claude dispatch")
    elif arm in ARMS and sha(binary) != dispatch["execServerSha256"]:
        raise ValueError("Exec server differs from dispatch")
    if arm in ARMS and (matched_image or binary == Path("claude")):
        verify_matched_fixture(arm, dispatch, claude=binary == Path("claude"))
    concurrency = policies and fixture_flags(dispatch["source"])["concurrency"]
    current_host = False
    if arm == "cohesive":
        checkpoint = read_json(stage / "evidence/cohesive/checkpoint.json")
        current_host = "recoveryHostSha256" in dispatch or "recoveryHostSha256" in checkpoint
        if current_host and (not concurrency or not observer or
                             any(row.get("recoveryHostSha256") != sha(RECOVERY_HOST)
                                 for row in (dispatch, checkpoint))):
            raise ValueError("Recovery observer differs from dispatch")
    concurrency_grade = caller_grade = None
    tasks = (observer_packet(),) if observer else (packet(arm), packet(arm, legacy=True))
    if concurrency:
        from caller_audit import audit as caller_grade
        from concurrency_audit import audit as concurrency_grade

        tasks = (concurrency_packet(),)
    elif arm != "cohesive" and dispatch["packet"].startswith(POLICY.prompt(concurrency_packet(arm))):
        from concurrency_audit import audit as concurrency_grade

        tasks = (concurrency_packet(arm),)
    elif policies and dispatch["packet"].startswith(POLICY.prompt(caller_packet())):
        from caller_audit import audit as caller_grade

        tasks = (caller_packet(),)
    if (not dispatch["packet"].startswith(tuple(map(POLICY.prompt, tasks))) or dispatch["tokens"] != POLICY.limit
            or dispatch.get("temporalImage") != temporal_image):
        raise ValueError("Wrong task or budget")
    dotnet = arm in DOTNET_ARMS
    if dotnet:
        # Historical packets did not declare an entry point. Keep their original invocation.
        legacy_tests = legacy_test_packet(dispatch["packet"], arm)
        grader = partial(dotnet_grade, arm=arm, stage=stage, observer=observer,
                         core_replay=fixed_core, legacy_tests=legacy_tests, policies=policies,
                         concurrency=concurrency, current_host=current_host)
    else:
        grader = partial(grade, temporal_image=temporal_image, native=True)
    assess(arm, output, destination, stage=stage, grader=grader, policy=POLICY,
           sdk=SDK if dotnet else None, native_audit=audit, caller_audit=caller_grade,
           concurrency_audit=concurrency_grade)


def fixture_flags(source):
    """Identify historical Cohesive options by their pinned source files, independent of CLI defaults."""
    adapter, = read_json(POLICIES / "dependency-manifest.json")["packages"]
    retention, = read_json(RETENTION / "dependency-manifest.json")["packages"]
    core, = CORE_REPLAY.glob("Cohesive.0.*.nupkg")
    entry = read_json(DURABLE / "observer-01/source.json")
    storage, = read_json(STORAGE / "dependency-manifest.json")["packages"]
    return dict(concurrency=source.get("packages/" + storage["file"]) == storage["sha256"],
                package_guides=any(name.startswith("docs/") for name in source),
                service_retention="packages/" + retention["file"] in source,
                observer=all(source.get(key) == digest for key, digest in entry.items()),
                fixed_core=f"packages/{core.name}" in source,
                policies="packages/" + adapter["file"] in source or configuration_for(source) in EFFICIENCY_ARMS,
                example=f"{EXAMPLE.name}/Program.cs" in source)


def select_fixture(args, source=None):
    """Default new Cohesive turns to the qualified fixture and reject conflicting replay switches."""
    args.concurrency = False
    if args.arm != "cohesive":
        if args.guides_only or args.legacy_fixture:
            raise ValueError("Cohesive fixture switches require the cohesive arm")
        return
    if source is not None:
        for name, enabled in fixture_flags(source).items():
            if getattr(args, name) and not enabled:
                raise ValueError(f"Archived fixture did not use --{name.replace('_', '-')}")
            setattr(args, name, enabled)
    elif not args.legacy_fixture:
        args.package_guides = args.service_retention = args.observer = args.fixed_core = args.policies = True
        args.example = not args.guides_only
        args.concurrency = True
    if args.guides_only and (args.example or args.legacy_fixture or not args.package_guides):
        raise ValueError("Guide-only selection conflicts with the requested fixture")


def main():
    """Stage one condition in an unused directory and run a single metered turn."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=[*ARMS, *DOTNET_ARMS])
    parser.add_argument("binary", type=Path, help="Codex exec server, or the literal claude for Claude Code")
    parser.add_argument("output", type=Path)
    parser.add_argument("--experiment", choices=[*CONFIGURATIONS, *EFFICIENCY_ARMS],
                        help="Defaults to compact for new Cohesive turns with the example")
    parser.add_argument("--temporal-image")
    parser.add_argument("--matched-image", action="store_true",
                        help="Reuse the original matched TypeScript image for a Codex repeat")
    parser.add_argument("--package-guides", action="store_true", help="Cohesive guide discovery diagnostic")
    parser.add_argument("--service-retention", action="store_true", help="Replay with the bounded service adapter")
    parser.add_argument("--observer", action="store_true", help="Use evaluator-owned native crash injection")
    parser.add_argument("--fixed-core", action="store_true", help="Author with the concurrent replay fix")
    parser.add_argument("--policies", action="store_true", help="Use the named ASP.NET policy adapter")
    examples = parser.add_mutually_exclusive_group()
    examples.add_argument("--example", action="store_true", help="Include runnable echo (Cohesive default)")
    examples.add_argument("--guides-only", action="store_true", help="Omit echo from the current Cohesive fixture")
    parser.add_argument("--legacy-fixture", action="store_true", help="Use explicitly selected historical Cohesive inputs")
    parser.add_argument("--grade-to", type=Path, help="Grade an existing frozen turn instead of dispatching")
    args = parser.parse_args()
    arm = args.arm
    claude = args.binary == Path("claude")
    output = args.output.resolve()
    source = None
    if args.grade_to and arm == "cohesive":
        source = read_json(output / "stage/evidence/cohesive/checkpoint.json")["source"]
    try:
        select_fixture(args, source)
    except ValueError as error:
        parser.error(str(error))
    current_host = arm == "cohesive" and not args.grade_to and not args.legacy_fixture
    if args.experiment is None:
        args.experiment = "compact" if current_host and args.example else "control"
    if args.experiment != "control" and (not args.concurrency or not args.example or args.grade_to):
        parser.error("Experiment supplements require a new current Cohesive turn with the example")
    if args.matched_image and arm not in ARMS:
        parser.error("Only TypeScript trials use a matched Node image")
    if arm == TEMPORAL_NET:
        if args.temporal_image and args.temporal_image != TEMPORAL_IMAGE:
            parser.error("Temporal .NET requires the pinned Temporal image")
        args.temporal_image = TEMPORAL_IMAGE
    elif bool(args.temporal_image) != (arm == "conventional-typescript"):
        parser.error("Only the Temporal condition requires --temporal-image")
    if args.package_guides and arm != "cohesive":
        parser.error("Package guide replay requires the matched Cohesive fixture")
    if args.service_retention and not args.package_guides:
        parser.error("Service retention replay requires --package-guides")
    if args.observer and not args.service_retention:
        parser.error("Native observer requires the bounded adapter trial")
    if args.fixed_core and not args.observer:
        parser.error("Fixed core trial requires --observer")
    if (args.example or args.policies) and not args.fixed_core:
        parser.error("The example and policy adapter require the fixed core and package guides")
    if args.grade_to:
        evaluate(arm, output, args.grade_to.resolve(), args.temporal_image, args.binary,
                 observer=args.observer, fixed_core=args.fixed_core, matched_image=args.matched_image, policies=args.policies)
        return
    if arm in ARMS:
        pinned = claude or args.matched_image
        baseline = read_json(DURABLE / "matched-01" / arm / "dispatch.json") if pinned else {}
        stage, image = stage_inputs(arm, output, args.temporal_image, image=baseline.get("authorImage"))
        if pinned:
            checkpoint = read_json(stage / "evidence" / arm / "checkpoint.json")
            if (checkpoint["source"] != baseline["source"] or args.temporal_image != baseline.get("temporalImage")
                    or checkpoint["databaseSha256"] != baseline["databaseSha256"]):
                raise ValueError("Wrong starting fixture for the matched comparison")
    else:
        options = dict(retention=args.service_retention, observer=args.observer, fixed_core=args.fixed_core,
                       policies=args.policies, concurrency=args.concurrency)
        stage = dotnet_stage(arm, output, **options)
        if args.package_guides:
            expose_guides(output, example=args.example, **options)
            if args.experiment != "control":
                supplement(output, args.experiment)
            if current_host:
                checkpoint = stage / "evidence/cohesive/checkpoint.json"
                record(checkpoint, dict(read_json(checkpoint), recoveryHostSha256=sha(RECOVERY_HOST)))
        image = None
    task_text = observer_packet() if args.observer else packet(arm)
    if arm != "cohesive" or args.concurrency:
        task_text = concurrency_packet(arm)
    (stage / "task.md").write_text(task_text)
    asyncio.run(author(arm, output / "trees", args.binary.resolve(), output / "session",
                       None, None, stage=stage, policy=POLICY, node_image=image,
                       dotnet_test_instructions=test_instructions(arm), claude=claude))


if __name__ == "__main__":
    main()
