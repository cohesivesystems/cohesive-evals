"""Restore the A1 reference and qualify authenticated activity against its live history."""
import argparse
from pathlib import Path
import secrets
import shutil
import sys
import subprocess
from contextlib import contextmanager, nullcontext

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "audit-history"))
import qualify as history
from activity_checks import exercise_activity, FIRST, PRIOR
from checks import observe, SAMPLE
from grade import WrongObservation, carried_database, compiled_host, http, scenario, serve
from grade_release import command
from rollback import sql
from sdk_release import upgrade
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files

SOURCE = HERE / "conventional"
# The private controls alter compiled behavior, never the trusted identity fixture or oracle.
SQL_CONTROLS = {
    "spoof": ("Activity.cs", 'http.User.FindFirstValue(ClaimTypes.NameIdentifier)!',
              'http.Request.Headers["X-Actor"].ToString()', "hold/attribution"),
    "rewrite-prior": ("Audit.cs", "Activity.Read(rows, 5)",
                      'Activity.Read(rows, 5) ?? new("unknown", "console", "guess", Guid.NewGuid())', "prior/order"),
    "split": ("Activity.cs", "Read(rows, 2)", "Read(rows, 2)! with { ChangeId = Guid.NewGuid() }",
              "cancel/stock"),
}


SDK = HERE / "cohesive"
MANIFEST = "e39adfbaa4c6bdb2c4a64a2b14ee43f9440635bc1221cfa9a0b6f1e51ca0de9b"
SDK_CONTROLS = {
    "spoof": SQL_CONTROLS["spoof"],
    "rewrite-prior": ("Activity.cs", "Results.Ok(entries)",
                      'Results.Ok(entries.Select(e => e with { Attribution = e.Attribution ?? '
                      'new("unknown", "console", "guess", Guid.NewGuid()) }))', "prior/order"),
    "split": ("Activity.cs", "Results.Ok(entries)",
              'Results.Ok(entries.Select(e => e.Attribution is { } a && e.Summary.StartsWith("Available ") '
              '? e with { Attribution = new(a.Actor, a.Source, a.Operation, Guid.NewGuid()) } : e))',
              "cancel/stock"),
}


def grant(host, dll=history.DLL):
    """Commit an edit using a real A1 binary before any application upgrade."""
    with serve(host, dll=dll):
        if http(host, "release-quantity", 1, "sample")[0] != 200:
            raise RuntimeError("Pre-upgrade grant failed")
        observe(host, "prior", "sample", SAMPLE, [(PRIOR, FIRST)])


def reference(pair, out, store, prior_sdk):
    """Persist A1 history on PostgreSQL or retain the old host for a direct Cosmos upgrade."""
    prior = out / "a1"
    prior.mkdir()
    if store == "conventional":
        parent = history.reconstruct(pair, prior)
        layout = history.HERE
    else:
        parent = history.sdk_parent(pair, prior, prior_sdk)
        layout = history.COHESIVE
    opening = prior / "opening.dump"
    evidence = history.TASKS / "remainder/evidence" / ("conventional" if layout == history.HERE else "cohesive")
    history.fixture(parent, opening, evidence, layout)
    app = history.variant(parent, prior, "reference", history.COSMOS if store == "cosmos" else layout, {})
    snapshot = out / "inherited.dump"
    with compiled_host(app) as (host, build):
        if build.returncode:
            raise RuntimeError("A1 build failed: " + (build.stdout + build.stderr)[-1200:])
        if store == "cosmos":
            # Retain binaries locally outside the project. Each variant uses a new emulator.
            binary = Path(history.DLL).parent
            # The compiler's output is on private tmpfs. Stream only its output directory.
            with (app / "oldbin.tar").open("wb") as archive:
                subprocess.run(["docker", "exec", "-w", f"/tmp/work/{binary}", host, "tar", "-cf", "-", "."],
                               check=True, stdout=archive, timeout=90)
            return app, opening, opening
        with carried_database(host, opening, sha(opening), snapshot) as db:
            if store == "conventional":
                sql(db, (history.REFERENCE / "migrate.sql").read_text())
            grant(host)
    return app, opening, snapshot


def application(parent, out, store, feed):
    """Apply and lock one A2 overlay. All controls inherit exactly these inputs."""
    work = out / "candidate"
    shutil.copytree(parent, work)
    source = SOURCE if store == "conventional" else SDK
    if source == SDK:
        upgrade(work, feed, "147e7120", MANIFEST)
    history.overlay(work, source / ("application.patch" if source == SOURCE else store + ".patch"))
    for folder in (source, HERE / "fixture"):
        for path in folder.glob("*.cs"):
            shutil.copyfile(path, work / history.PROJECT / path.name)
    return work


def variant(parent, out, name, controls):
    """Require a unique source location for each deliberate defect."""
    work = out / name
    shutil.copytree(parent, work)
    if name in controls:
        file, anchor, replacement, _ = controls[name]
        path = work / history.PROJECT / file
        code = path.read_text()
        if code.count(anchor) != 1:
            raise ValueError("Ambiguous defect anchor: " + name)
        path.write_text(code.replace(anchor, replacement))
    return work


def cosmos_interrupt(host):
    """Require a new batch conflict on every invocation, including retained checks on this host."""
    # The logical container changes between schedules but the application's /tmp survives.
    command(host, "truncate", "-s", "0", "/tmp/batch-aborted")
    return history.cosmos_abort(host)


@contextmanager
def database(host, snapshot, digest, store, *, prior=False):
    """Yield fault and migration hooks for an isolated fresh or previously edited database."""
    if store == "cosmos":
        history.import_orders(host, snapshot, digest)
        if prior:
            grant(host, dll="oldbin/" + Path(history.DLL).name)
        yield lambda: cosmos_interrupt(host), lambda: None
        return

    with carried_database(host, snapshot, digest) as db:
        def migrate():
            """Apply conventional SQL. The SDK hosts install audit policies during binding."""
            if store == "conventional":
                if not prior:
                    sql(db, (history.REFERENCE / "migrate.sql").read_text())
                sql(db, (SOURCE / "migrate.sql").read_text())

        migrate()
        layout = history.COHESIVE if store == "postgres" else history.HERE
        fault = (layout / "rollback.sql").read_text()
        yield lambda: history.postgres_abort(db, fault), migrate


def retained(host, opening, store):
    """Give prior clients an operator credential and repeat the original schedules on clean restores."""
    command(host, "sh", "-ec", """printf 'header = "Authorization: Bearer %s"\\n' "$ACTIVITY_A" > "$HOME/.curlrc" """)
    digest = sha(opening)
    with database(host, opening, digest, store) as hooks:
        result = history.exercise(host, *hooks)
    schedules = []
    for seed, name in enumerate(("cancel-first", "ship-first", "race", "race", "race"), 1071):
        with database(host, opening, digest, store):
            record = scenario(host, name, seed)
            schedules.append(dict(schedule=name, seed=seed, observations=len(record["checks"])))
    return dict(history=result, cancellation=schedules)


def run(work, opening, snapshot, digest, keep, store):
    """Classify build failures separately and only count a named behavioral failure as detection."""
    tokens = [secrets.token_hex(20) for _ in range(3)]
    environment = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    with compiled_host(work, environment=environment) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        try:
            emulator = history.cosmos_emulator(host, history.EMULATOR) if store == "cosmos" else nullcontext()
            if store == "cosmos":
                command(host, "mkdir", "oldbin")
                command(host, "tar", "-xf", "oldbin.tar", "-C", "oldbin")
            with emulator:
                with database(host, snapshot, digest, store, prior=True) as hooks:
                    result = exercise_activity(host, tokens, *hooks)
                if keep:
                    result["retained"] = retained(host, opening, store)
                return result
        except WrongObservation as error:
            return error.result


def main():
    """Write provenance and per-control results to a fresh directory, failing on unexpected outcomes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--store", choices=("conventional", "postgres", "cosmos"), default="conventional")
    parser.add_argument("--prior-sdk", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    store = args.store
    if store != "conventional" and (not args.prior_sdk or not args.sdk):
        parser.error("Both SDK releases are required for a Cohesive upgrade")
    out = args.output.resolve()
    out.mkdir(parents=True)
    prior, opening, snapshot = reference(args.pair.resolve(), out, store, args.prior_sdk)
    parent = application(prior, out, store, args.sdk)
    controls = SQL_CONTROLS if store == "conventional" else SDK_CONTROLS
    digest = sha(snapshot)
    report = dict(store=store, snapshot=digest, task=sha(HERE / "task.md"), grader=sha(HERE / "activity_checks.py"),
                  fixture=files(HERE / "fixture"), runner=sha(Path(__file__)), inputs=files(SOURCE if store == "conventional" else SDK), results={})
    report.update(predecessor=sha(history.HERE / "qualify.py"), opening=sha(opening))
    if store != "conventional":
        report.update(previousSdk=history.MANIFEST, sdk=MANIFEST,
                      lock=sha(parent / history.PROJECT / "packages.lock.json"))
    if store == "cosmos":
        report.update(emulator=history.EMULATOR, previousArchive=sha(prior / "oldbin.tar"))
    for name in ("reference", *controls):
        work = variant(parent, out, name, controls)
        result = run(work, opening, snapshot, digest, name == "reference", store)
        if name in controls and result["kind"] == "behavioral":
            # Do not archive ephemeral IDs or any credentials leaked by a defective implementation.
            result = dict(kind="behavioral", assertion=result["assertion"])
        report["results"][name] = result
        dump(out / "results.json", report)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name in controls:
            if result["kind"] != "behavioral" or result["assertion"] != controls[name][-1]:
                raise RuntimeError("Missed control: " + name)
        elif result["kind"] != "passed":
            raise RuntimeError("A2 reference did not pass")


if __name__ == "__main__":
    main()
