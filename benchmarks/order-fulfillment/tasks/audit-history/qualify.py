"""Qualify committed history on the repaired v1 hosts with isolated PostgreSQL and Cosmos stores."""
import argparse
from contextlib import contextmanager
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
REFERENCE = HERE / "reference"
COHESIVE = HERE / "cohesive"
COSMOS = HERE / "cosmos"
EMULATOR = "mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator@sha256:a8b93e25520e999d867ed3949e7de7f4ff3ddab23ca95fa6f90230de5dd9729b"
MANIFEST = "05c530ccc1e2739fa32cd93e2a67c12f646b82a68aa2c46f80950f8255c93e44"
COMPATIBILITY = TASKS / "dual-approval/adoption/explain/commitment-pause/authoring/registration-trial/partition/starter.patch"
sys.path.insert(0, str(TASKS / "remainder"))
from grade import WrongObservation, carried_database, compiled_host, get, grade, scenario, serve
from grade_release import DLL, command
from participant import PROJECT, files, stage
from sdk_release import checked, relock
from rollback import scalar, sql
from warehouse_cosmos import cosmos_emulator
from cohesive_evals.harness.sandbox import stage_packages
from cohesive_evals.evidence import dump, read_json, sha
from checks import exercise

# Each control changes a single output property in the compiled server.
CONTROLS = {
    "swapped": ("new Delta(before, after)", "new Delta(after, before)", "grant/fields"),
    "duplicate": ("changes.Add(Describe(previous, current));",
                  "changes.Add(Describe(previous, current)); changes.Add(changes[^1]);", "grant/count"),
    "summary": ('{Display(before)} → {Display(after)}',
                '{Display(after)} → {Display(after)}', "grant/summary"),
    "private": ("new { id, opening, changes }",
                'new { id, opening, changes, privateNote = "private-opening-marker" }', "opening/envelope"),
}
SDK_CONTROLS = {
    "private": ("EntityAudit.For(domain.Orders)", "EntityAudit.For(domain.Orders).Field(x => x.PrivateNote)",
                "opening/opening"),
    "summary": ('"Released allowance"', '"Remaining"', "grant/summary"),
}


def overlay(work, path):
    """Apply a frozen patch to a disposable source copy, rejecting any context drift."""
    subprocess.run(["git", "apply", "--no-index", path], cwd=work, check=True)


def reconstruct(pair, out):
    """Rebuild the repaired application and check it against the next step's source seal."""
    source = out / "source"
    shutil.copytree(pair / "conventional", source)
    overlay(source, TASKS.parent / "lifecycle-sequences/reference/conventional.patch")
    overlay(source, TASKS / "checkpoint/conventional.patch")
    parent = out / "parent"
    stage(source, parent, cache=Path.home() / ".nuget/packages", cohesive=False)
    overlay(parent, TASKS / "driver/evidence/partial-release-01/conventional/submission.patch")
    overlay(parent, TASKS / "remainder/evidence/conventional/session/submission.patch")
    overlay(parent, TASKS / "remainder/repairs/conventional.patch")
    if files(parent) != read_json(TASKS / "ranked/evidence/conventional/checkpoint.json")["source"]:
        raise ValueError("Repaired remainder parent differs from the sealed source")
    return parent


def sdk_parent(pair, out, feed):
    """Verify the repaired C# sources before changing the package closure and generator syntax."""
    source = out / "source"
    shutil.copytree(pair / "cohesive", source)
    overlay(source, TASKS / "partial-release/host.patch")
    overlay(source, TASKS / "remainder/repairs/cohesive.patch")
    parent = out / "parent"
    stage(source, parent, cache=Path.home() / ".nuget/packages", cohesive=False)
    sealed = read_json(TASKS / "ranked/evidence/cohesive/checkpoint.json")["source"]
    expected = {k: v for k, v in sealed.items() if k.endswith(".cs")}
    if {k: v for k, v in files(parent).items() if k.endswith(".cs")} != expected:
        raise ValueError("Repaired Cohesive sources differ from the sealed parent")

    # The new SDK has a different package set. Replace the entire SDK in this copy only.
    manifest = read_json(checked(feed / "dependency-manifest.json", MANIFEST))
    packages = parent / "packages"
    for old in packages.glob("Cohesive.*.nupkg"):
        old.unlink()
    for item in manifest["packages"]:
        shutil.copy(checked(feed / item["file"], item["sha256"]), packages)
    project = parent / PROJECT / "Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace("439aa6a9", manifest["sourceRevision"][:8]))
    overlay(parent, COMPATIBILITY)
    # Declare the synthetic marker too. Otherwise schema validation rejects the fixture.
    overlay(parent, COHESIVE / "private-field.patch")
    relock(parent, str(PROJECT))
    return parent


def fixture(parent, snapshot, evidence, layout):
    """Migrate the original partially shipped order with the old app and freeze a second order."""
    digest = read_json(evidence / "checkpoint.json")["databaseSha256"]
    with compiled_host(parent) as (host, build):
        if build.returncode:
            raise RuntimeError("Parent build failed: " + (build.stdout + build.stderr)[-1500:])
        with carried_database(host, evidence / "database.dump", digest, snapshot) as db:
            if layout == COHESIVE:
                sql(db, (TASKS / "remainder/repairs/cohesive.sql").read_text())
            else:
                command(host, "dotnet", DLL, "--migrate-only=true")
            sql(db, (layout / "fixture.sql").read_text())
            with serve(host):
                for key, shipped in [("legacy", 1), ("sample", 0)]:
                    expected = dict(id=key, status="Packed", shipped=shipped, cancelled=0, outstanding=3 - shipped)
                    if get(host, f"/orders/{key}/reservation-balance") != (200, expected):
                        raise ValueError("Wrong pre-upgrade balance for " + key)
    return digest


def variant(parent, out, name, layout, controls):
    """Install the reference route and optionally plant exactly one deliberate defect."""
    work = out / name
    shutil.copytree(parent, work)
    if layout in (COHESIVE, COSMOS):
        overlay(work, COHESIVE / "history.patch")
        if layout == COSMOS:
            place_cosmos(work)
        target = work / PROJECT / "FulfillmentBackend.cs"
    else:
        overlay(work, REFERENCE / "route.patch")
        target = work / PROJECT / "Audit.cs"
        shutil.copyfile(REFERENCE / "Audit.cs", target)
    if name in controls:
        code = target.read_text()
        anchor, replacement, _ = controls[name]
        if code.count(anchor) != 1:
            raise ValueError("Ambiguous control anchor for " + name)
        target.write_text(code.replace(anchor, replacement))
    return work


def place_cosmos(work):
    """Move the reference to Cosmos and overlay the evaluator's final-operation fault hook."""
    overlay(work, COSMOS / "placement.patch")
    overlay(work, COSMOS / "rollback.patch")
    for file in COSMOS.glob("*.cs"):
        shutil.copyfile(file, work / PROJECT / file.name)
    lock = COSMOS / "packages.lock.json"
    shutil.copyfile(lock, work / PROJECT / lock.name)
    # Reuse the checked SDK packages and fill in the locked client closure from the local cache.
    (work / "cosmos-packages").mkdir()
    stage_packages(lock, work / "packages", Path.home() / ".nuget/packages", work / "cosmos-packages")
    for package in (work / "cosmos-packages").iterdir():
        package.replace(work / "packages" / package.name)


@contextmanager
def postgres_abort(db, fault):
    """Require a deferred error after both application writes, witnessed outside rollback."""
    sql(db, fault)
    try:
        yield
        if scalar(db, "SELECT is_called FROM audit_fault_witness") != "t":
            raise RuntimeError("The deferred commit fault was never reached")
    finally:
        sql(db, "DROP FUNCTION interrupt_cancel() CASCADE")


@contextmanager
def cosmos_abort(host):
    """Require a native conflict on the injected final batch operation, never just an HTTP 500."""
    command(host, "touch", "/tmp/interrupt-cancel")
    try:
        yield
        if command(host, "cat", "/tmp/batch-aborted", check=False).stdout != "duplicate":
            raise RuntimeError("The native batch fault was never reached")
    finally:
        command(host, "unlink", "/tmp/interrupt-cancel")


def import_orders(host, snapshot, digest):
    """Copy verified pre-audit rows to a new container, disconnecting PostgreSQL before HTTP starts."""
    with carried_database(host, snapshot, digest):
        result = command(host, "dotnet", DLL, "--import-orders", check=False)
        if result.returncode:
            raise RuntimeError("Cosmos import failed: " + (result.stderr + result.stdout)[:1600])


def run(work, snapshot, digest, layout):
    """Grade a fresh restore. Build errors and infrastructure exceptions cannot kill controls."""
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        try:
            if layout == COSMOS:
                with cosmos_emulator(host, EMULATOR):
                    import_orders(host, snapshot, digest)
                    return exercise(host, lambda: cosmos_abort(host), lambda: None)
            with carried_database(host, snapshot, digest) as db:
                def migrate():
                    """SDK installation runs at startup. Apply standalone SQL for the conventional host."""
                    if layout == HERE:
                        sql(db, (REFERENCE / "migrate.sql").read_text())

                migrate()
                fault = (layout / "rollback.sql").read_text()
                return exercise(host, lambda: postgres_abort(db, fault), migrate)
        except WrongObservation as error:
            return error.result


def retained_cosmos(work, snapshot, digest):
    """Repeat the inherited two serial schedules and three races on independent native containers."""
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        records = []
        with cosmos_emulator(host, EMULATOR):
            for seed, variant in enumerate(("cancel-first", "ship-first", "race", "race", "race"), 1071):
                import_orders(host, snapshot, digest)
                try:
                    records.append(scenario(host, variant, seed))
                except WrongObservation as error:
                    return dict(**error.result, scenario=variant, prior=records)
        return dict(kind="passed", scenarios=records)


def main():
    """Write hashes and outcomes to a fresh directory, exiting nonzero on any unexpected result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path, help="Unmodified output from tasks/build.py")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Run the Cohesive reference with this flat release directory")
    parser.add_argument("--cosmos", action="store_true", help="Move the Cohesive reference to Cosmos before enrollment")
    args = parser.parse_args()
    if args.cosmos and not args.sdk:
        parser.error("--cosmos requires --sdk")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "opening.dump"
    arm = "cohesive" if args.sdk else "conventional"
    source = COHESIVE if args.sdk else HERE
    layout = COSMOS if args.cosmos else source
    evidence = TASKS / "remainder/evidence" / arm
    parent = sdk_parent(args.pair, out, args.sdk) if args.sdk else reconstruct(args.pair, out)
    initial = fixture(parent, snapshot, evidence, source)
    digest = sha(snapshot)
    results = {}
    report = dict(parentDatabaseSha256=initial, openingDatabaseSha256=digest,
                  arm=arm, inputs=files(COHESIVE if args.sdk else REFERENCE),
                  task=sha(HERE / "task.md"), fixture=sha(source / "fixture.sql"),
                  grader=sha(HERE / "checks.py"), placement="cosmos" if args.cosmos else "postgres",
                  runner=sha(Path(__file__)), results=results)
    if args.sdk:
        report.update(manifestSha256=MANIFEST, compatibility=sha(COMPATIBILITY),
                      lock=sha(parent / PROJECT / "packages.lock.json"))
    migration = None if args.sdk else REFERENCE / "migrate.sql"
    if args.cosmos:
        report.update(emulator=EMULATOR, placementInputs=files(COSMOS),
                      fault=sha(COSMOS / "rollback.patch"), lock=sha(COSMOS / "packages.lock.json"))
    else:
        report["fault"] = sha(layout / "rollback.sql")
    controls = SDK_CONTROLS if args.sdk else CONTROLS
    for name in ("reference", *controls):
        work = variant(parent, out, name, layout, controls)
        result = run(work, snapshot, digest, layout)
        results[name] = result
        dump(out / "results.json", report)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name in controls:
            if result["kind"] != "behavioral" or result["assertion"] != controls[name][2]:
                raise RuntimeError(f"Control missed its designated assertion: {name}")
        elif result["kind"] != "passed":
            raise RuntimeError("Reference failed qualification")

    # Run the inherited cancellation schedules on fresh copies of the same opening archive.
    retained = out / "retained"
    retained.mkdir()
    (retained / "database.dump").symlink_to(snapshot)
    dump(retained / "checkpoint.json", {"databaseSha256": digest})
    result = (retained_cosmos(out / "reference", snapshot, digest) if args.cosmos
              else grade(out / "reference", retained, None, migration))
    dump(out / "retained.json", result)
    if result["kind"] != "passed":
        raise RuntimeError("Inherited cancellation suite failed. See retained.json")
    report["retained"] = [{"schedule": row["scenario"], "seed": row["seed"], "observations": len(row["checks"])}
                          for row in result["scenarios"]]
    dump(out / "results.json", report)


if __name__ == "__main__":
    main()
