"""Qualify committed history on either repaired v1 host in isolated containers."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
REFERENCE = HERE / "reference"
COHESIVE = HERE / "cohesive"
MANIFEST = "b115425c33aa7d763412f60a8f21d7ab338d12619b77576957a1f31796a36492"
COMPATIBILITY = TASKS / "dual-approval/adoption/explain/commitment-pause/authoring/registration-trial/partition/starter.patch"
sys.path.insert(0, str(TASKS / "remainder"))
from grade import WrongObservation, carried_database, compiled_host, get, grade, serve
from grade_release import DLL, command
from participant import PROJECT, files, stage
from sdk_release import checked, relock
from rollback import sql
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
    if layout == COHESIVE:
        overlay(work, COHESIVE / "history.patch")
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


def run(work, snapshot, digest, migration, fault):
    """Grade a fresh restore. Build errors and infrastructure exceptions cannot kill controls."""
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with carried_database(host, snapshot, digest) as db:
            if migration:
                sql(db, migration)
            try:
                return exercise(host, db, migration, fault)
            except WrongObservation as error:
                return error.result


def main():
    """Write hashes and outcomes to a fresh directory, exiting nonzero on any unexpected result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path, help="Unmodified output from tasks/build.py")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Run the Cohesive reference with this flat release directory")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "opening.dump"
    arm = "cohesive" if args.sdk else "conventional"
    layout = COHESIVE if args.sdk else HERE
    evidence = TASKS / "remainder/evidence" / arm
    parent = sdk_parent(args.pair, out, args.sdk) if args.sdk else reconstruct(args.pair, out)
    initial = fixture(parent, snapshot, evidence, layout)
    digest = sha(snapshot)
    results = {}
    report = dict(parentDatabaseSha256=initial, openingDatabaseSha256=digest,
                  arm=arm, inputs=files(COHESIVE if args.sdk else REFERENCE),
                  task=sha(HERE / "task.md"), fixture=sha(layout / "fixture.sql"),
                  fault=sha(layout / "rollback.sql"), grader=sha(HERE / "checks.py"),
                  runner=sha(Path(__file__)), results=results)
    if args.sdk:
        report.update(manifestSha256=MANIFEST, compatibility=sha(COMPATIBILITY),
                      lock=sha(parent / PROJECT / "packages.lock.json"))
    migration = None if args.sdk else REFERENCE / "migrate.sql"
    controls = SDK_CONTROLS if args.sdk else CONTROLS
    for name in ("reference", *controls):
        work = variant(parent, out, name, layout, controls)
        result = run(work, snapshot, digest, migration.read_text() if migration else None,
                     (layout / "rollback.sql").read_text())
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
    result = grade(out / "reference", retained, None, migration)
    dump(out / "retained.json", result)
    if result["kind"] != "passed":
        raise RuntimeError("Inherited cancellation suite failed. See retained.json")
    report["retained"] = [{"schedule": row["scenario"], "seed": row["seed"], "observations": len(row["checks"])}
                          for row in result["scenarios"]]
    dump(out / "results.json", report)


if __name__ == "__main__":
    main()
