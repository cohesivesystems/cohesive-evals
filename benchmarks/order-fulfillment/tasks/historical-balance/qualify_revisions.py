"""Qualify revision reads after real A1 and A2 edits on a private, offline copy of each store."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "audit-attribution"))
import qualify_activity as activity
from qualify_activity import history
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from cohesive_evals.runtimes import dotnet
from grade import WrongObservation, carried_database, compiled_host
from grade_release import command
from revision_checks import exercise
from rollback import scalar, sql

FIXTURE = HERE / "fixture"
PREVIOUS = dotnet("previous/" + str(history.PROJECT), "previous/" + history.DLL, "http://127.0.0.1:5088")
# Only an exact behavioral failure on an otherwise valid lookup qualifies as detection.
SQL_CONTROLS = {
    "latest": ("OrderRevisions.cs", "ORDER BY position OFFSET $2",
               "ORDER BY position DESC OFFSET ($2 * 0)", "upgrade/sample/1"),
    "shift": ("OrderRevisions.cs", "OFFSET $2", "OFFSET greatest(0, $2 - 1)", "upgrade/sample/2"),
}
SDK_CONTROLS = {
    "latest": ("OrderRevisions.cs", "history.Changes.Take(revision)", "history.Changes", "upgrade/sample/1"),
    "shift": ("OrderRevisions.cs", "Take(revision)", "Take(revision - 1)", "upgrade/sample/2"),
}


def prepare(parent, out, store, source):
    """Keep an unmodified A2 build beside the new application, using the same locked dependencies."""
    work = out / "revision"
    shutil.copytree(parent, work)
    project = work / history.PROJECT
    shutil.copytree(project, work / "previous" / history.PROJECT)
    history.overlay(work, FIXTURE / "authentication.patch")
    history.overlay(work, source / "route.patch")
    shutil.copy(source / "OrderRevisions.cs", project)
    if store == "cosmos":
        history.overlay(work, FIXTURE / "cosmos.patch")
        shutil.copy(FIXTURE / "DocumentVersions.cs", project)
    return work


def postgres_versions(db):
    """Hash every application table's row versions and contents, including receipts and pending work."""
    # Table names come only from the restored catalog. xmin catches even same-value rewrites.
    value = scalar(db, """
        SELECT md5(string_agg(format('%I.%I', schemaname, tablename) ||
            query_to_xml(format('SELECT xmin::text AS version, to_jsonb(t)::text AS contents
                FROM %I.%I t ORDER BY 1, 2', schemaname, tablename), false, false, '')::text,
            '' ORDER BY schemaname, tablename))
        FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
            AND schemaname NOT LIKE 'pg_%'
        """)
    if len(value) != 32:
        raise RuntimeError("Missing PostgreSQL version evidence")
    return value


def cosmos_versions(host):
    """Ask the isolated fixture for the ordered document-version digest, never the application API."""
    digest = command(host, "dotnet", history.DLL, "--document-versions").stdout.strip().splitlines()[-1]
    if len(digest) != 64:
        raise RuntimeError("Missing Cosmos version evidence")
    return digest


@contextmanager
def restore(host, store, snapshot, digest):
    """Expose only native commit interruption and observation to the independent ledger."""
    if store == "cosmos":
        command(host, "mkdir", "oldbin")
        command(host, "tar", "-xf", "oldbin.tar", "-C", "oldbin")
        with history.cosmos_emulator(host, history.EMULATOR):
            with activity.database(host, snapshot, digest, store, prior=True) as (interrupt, _):
                yield interrupt, lambda: cosmos_versions(host)
        return
    with carried_database(host, snapshot, digest) as db:
        if store == "conventional":
            sql(db, (activity.SOURCE / "migrate.sql").read_text())
        layout = history.HERE if store == "conventional" else history.COHESIVE
        fault = (layout / "rollback.sql").read_text()
        yield lambda: history.postgres_abort(db, fault), lambda: postgres_versions(db)


def run(work, store, snapshot, digest):
    """Grade one variant. Prior host and fixture failures cannot qualify as caught defects."""
    tokens = [secrets.token_hex(20) for _ in range(3)]
    environment = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    with compiled_host(work, environment=environment) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1200:])
        command(host, *PREVIOUS.build, timeout=120)
        with restore(host, store, snapshot, digest) as (interrupt, fingerprint):
            try:
                return exercise(host, tokens, "previous/" + history.DLL, interrupt, fingerprint)
            except WrongObservation as error:
                return error.result


def main():
    """Prepare a fresh lineage, qualify both controls, then rerun A2 and its inherited checks."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--store", choices=("conventional", "postgres", "cosmos"), required=True)
    parser.add_argument("--prior-sdk", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    store = args.store
    conventional = store == "conventional"
    if not conventional and (not args.prior_sdk or not args.sdk):
        parser.error("Both SDK releases are required for a Cohesive upgrade")
    out = args.output.resolve()
    out.mkdir(parents=True)
    a1, opening, snapshot = activity.reference(args.pair.resolve(), out, store, args.prior_sdk)
    a2 = activity.application(a1, out, store, args.sdk)
    source = HERE / ("conventional" if conventional else "cohesive")
    parent = prepare(a2, out, store, source)
    controls = SQL_CONTROLS if conventional else SDK_CONTROLS
    digest = sha(snapshot)
    report = dict(store=store, snapshot=digest, task=sha(HERE / "task.md"), runner=sha(Path(__file__)),
                  oracle=sha(HERE / "revision_checks.py"), fixture=files(FIXTURE), inputs=files(source),
                  predecessor=sha(activity.HERE / "qualify_activity.py"), previousProject=files(a2 / history.PROJECT),
                  results={})
    if not conventional:
        report.update(previousSdk=history.MANIFEST, sdk=activity.MANIFEST)
    if store == "cosmos":
        report.update(emulator=history.EMULATOR)
    for name in ("reference", *controls):
        work = activity.variant(parent, out, name, controls)
        result = run(work, store, snapshot, digest)
        report["results"][name] = result
        dump(out / "results.json", report)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name in controls:
            if result["kind"] != "behavioral" or result["assertion"] != controls[name][-1]:
                raise RuntimeError("Missed control: " + name)
        elif result["kind"] != "passed":
            raise RuntimeError("Historical reference failed")

    retained = activity.run(out / "reference", opening, snapshot, digest, True, store)
    report["retained"] = retained
    dump(out / "results.json", report)
    if retained["kind"] != "passed":
        raise RuntimeError("Inherited qualification failed")


if __name__ == "__main__":
    main()
