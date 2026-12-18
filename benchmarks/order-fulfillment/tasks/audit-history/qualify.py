"""Qualify the order history checks on the repaired conventional v1 host in isolated containers."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
PARENT = TASKS / "remainder/evidence/conventional"
REFERENCE = HERE / "reference"
sys.path.insert(0, str(TASKS / "remainder"))
from grade import WrongObservation, carried_database, compiled_host, get, serve
from grade_release import DLL, command
from participant import PROJECT, files, stage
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
    overlay(parent, PARENT / "session/submission.patch")
    overlay(parent, TASKS / "remainder/repairs/conventional.patch")
    if files(parent) != read_json(TASKS / "ranked/evidence/conventional/checkpoint.json")["source"]:
        raise ValueError("Repaired remainder parent differs from the sealed source")
    return parent


def fixture(parent, snapshot):
    """Migrate the original partially shipped order with the old app and freeze a second order."""
    digest = read_json(PARENT / "checkpoint.json")["databaseSha256"]
    with compiled_host(parent) as (host, build):
        if build.returncode:
            raise RuntimeError("Parent build failed: " + (build.stdout + build.stderr)[-1500:])
        with carried_database(host, PARENT / "database.dump", digest, snapshot) as db:
            command(host, "dotnet", DLL, "--migrate-only=true")
            sql(db, (HERE / "fixture.sql").read_text())
            with serve(host):
                for key, shipped in [("legacy", 1), ("sample", 0)]:
                    expected = dict(id=key, status="Packed", shipped=shipped, cancelled=0, outstanding=3 - shipped)
                    if get(host, f"/orders/{key}/reservation-balance") != (200, expected):
                        raise ValueError("Wrong pre-upgrade balance for " + key)
    return digest


def variant(parent, out, name):
    """Install the reference route and optionally plant exactly one deliberate defect."""
    work = out / name
    shutil.copytree(parent, work)
    overlay(work, REFERENCE / "route.patch")
    code = (REFERENCE / "Audit.cs").read_text()
    if name in CONTROLS:
        anchor, replacement, _ = CONTROLS[name]
        if code.count(anchor) != 1:
            raise ValueError("Ambiguous control anchor for " + name)
        code = code.replace(anchor, replacement)
    (work / PROJECT / "Audit.cs").write_text(code)
    return work


def run(work, snapshot, digest):
    """Grade a fresh restore. Build errors and infrastructure exceptions cannot kill controls."""
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with carried_database(host, snapshot, digest) as db:
            migration = (REFERENCE / "migrate.sql").read_text()
            sql(db, migration)
            try:
                return exercise(host, db, migration)
            except WrongObservation as error:
                return error.result


def main():
    """Write hashes and outcomes to a fresh directory, exiting nonzero on any unexpected result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path, help="Unmodified output from tasks/build.py")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "opening.dump"
    parent = reconstruct(args.pair, out)
    initial = fixture(parent, snapshot)
    digest = sha(snapshot)
    results = {}
    report = dict(parentDatabaseSha256=initial, openingDatabaseSha256=digest,
                  inputs=files(REFERENCE), task=sha(HERE / "task.md"), fixture=sha(HERE / "fixture.sql"),
                  fault=sha(HERE / "rollback.sql"), grader=sha(HERE / "checks.py"),
                  runner=sha(Path(__file__)), results=results)
    for name in ("reference", *CONTROLS):
        result = run(variant(parent, out, name), snapshot, digest)
        results[name] = result
        dump(out / "results.json", report)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name in CONTROLS:
            if result["kind"] != "behavioral" or result["assertion"] != CONTROLS[name][2]:
                raise RuntimeError(f"Control missed its designated assertion: {name}")
        elif result["kind"] != "passed":
            raise RuntimeError("Reference failed qualification")


if __name__ == "__main__":
    main()
