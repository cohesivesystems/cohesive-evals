"""Qualify partner order intake on a sealed A2 parent, in fresh offline PostgreSQL fixtures."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent / "historical-balance"
sys.path.insert(0, str(HISTORY))
from qualify_revisions import activity, history, postgres_versions, compiled_host, carried_database, sql, scalar
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from intake_checks import exercise

SOURCE = HERE / "conventional"
# Simulate an application creating an order outside its acceptance transaction.
ORPHAN = """await using (var orphan = database.CreateCommand(
                "INSERT INTO orders(id,status) VALUES (gen_random_uuid()::text,'Draft')"))
                await orphan.ExecuteNonQueryAsync(ct);
            """
CONTROLS = {
    "duplicate-retry": ("PartnerOrders.cs", "await using var lookup =", ORPHAN + "await using var lookup =",
                        "restart/no-writes"),
    "split-commit": ("PartnerOrders.cs", "await tx.CommitAsync(ct);", ORPHAN + "await tx.CommitAsync(ct);",
                     "abort/rollback"),
    "extra-order": ("PartnerOrders.cs", "await publish.ExecuteNonQueryAsync(ct);",
                    """publish.BatchCommands.Add(new NpgsqlBatchCommand(
            "INSERT INTO orders(id,status) VALUES ('extra','Draft')"));
        await publish.ExecuteNonQueryAsync(ct);""", "lost/effects"),
    "shared-source": ("PartnerOrders.cs", "http.User.FindFirstValue(ClaimTypes.NameIdentifier)!",
                      '"partner-a"', "partner-b/distinct"),
    "accept-conflict": ("PartnerOrders.cs", " || row.GetInt32(2) != input.Quantity", "", "restart/conflict"),
    "spoof": ("Activity.cs", "http.User.FindFirstValue(ClaimTypes.NameIdentifier)!", '"forged"',
                     "/inventory/sample-stock/attribution"),
}


@contextmanager
def interrupt(db):
    """Fail only at commit. Never credit a generic server error without the sequence witness."""
    sql(db, (HERE / "fixture/rollback.sql").read_text())
    try:
        yield
        if scalar(db, "SELECT is_called FROM intake_witness") != "t":
            raise RuntimeError("Commit interruption did not fire")
    finally:
        sql(db, "DROP FUNCTION abort_intake() CASCADE")


def counts(db):
    """Observe absolute row counts and fixture stock independently of API filtering."""
    values = scalar(db, """
        SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM reservations),
               (SELECT available FROM inventory WHERE sku='sample-stock')
        """)
    return tuple(int(value) for value in values.split("|"))


def run(work, snapshot, digest):
    """Keep build and fixture failures distinct from grader observations."""
    credentials = [secrets.token_hex(20) for _ in range(5)]
    env = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b"), credentials))
    with compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with carried_database(host, snapshot, digest) as db:
            sql(db, (activity.SOURCE / "migrate.sql").read_text())
            try:
                return exercise(host, credentials, lambda: interrupt(db), lambda: postgres_versions(db),
                                lambda: counts(db))
            except WrongObservation as error:
                return error.result


def qualify(prior, out, report):
    """Use the pre-H1 candidate and A1 dumps only. Validate source before adding fixture hooks."""
    parent = prior / "candidate"
    snapshot = prior / "inherited.dump"
    opening = prior / "a1/opening.dump"
    pin = HISTORY / "conventional-results.json"
    baseline = json.loads(pin.read_text())
    evidence = json.loads((prior / "results.json").read_text())
    # A2 did not record the fully assembled project. H1 sealed that same A2 input before patching.
    if files(parent / history.PROJECT) != baseline["previousProject"]:
        raise ValueError("Expected sealed conventional A2 source")
    expected = json.loads((activity.HERE / "conventional-results.json").read_text())
    for name in ("store", "task", "grader", "fixture", "runner", "inputs", "predecessor"):
        if evidence[name] != expected[name]:
            raise ValueError("Unexpected A2 " + name)
    if evidence["results"]["reference"]["kind"] != "passed":
        raise ValueError("A passing parent qualification is required")
    if sha(snapshot) != evidence["snapshot"] or sha(opening) != evidence["opening"]:
        raise ValueError("Parent fixture changed")
    source = out / "candidate"
    shutil.copytree(parent, source)
    history.overlay(source, HERE / "fixture/identity.patch")
    history.overlay(source, SOURCE / "route.patch")
    shutil.copy(SOURCE / "PartnerOrders.cs", source / history.PROJECT)
    report.update(previousProject=baseline["previousProject"], parent=sha(activity.HERE / "conventional-results.json"),
                  fixtureRecord=sha(prior / "results.json"), snapshot=sha(snapshot), opening=sha(opening),
                  application=files(source / history.PROJECT), task=sha(HERE / "task.md"),
                  oracle=sha(HERE / "intake_checks.py"), runner=sha(Path(__file__)),
                  fixture=files(HERE / "fixture"), inputs=files(SOURCE), results={})
    for name in ("reference", *CONTROLS):
        work = activity.variant(source, out, name, CONTROLS)
        result = run(work, snapshot, report["snapshot"])
        # Store the named observation only. Defective responses may expose opaque identities.
        if result["kind"] == "behavioral":
            result = dict(kind="behavioral", assertion=result["assertion"])
        report["results"][name] = result
        dump(out / "results.json", report)
        print(name, result, flush=True)
        if name in CONTROLS:
            if result["kind"] != "behavioral" or result["assertion"] != CONTROLS[name][-1]:
                raise RuntimeError("Control missed its intended assertion: " + name)
        elif result["kind"] != "passed":
            raise RuntimeError("Partner intake failed")
    report["retained"] = activity.run(out / "reference", opening, snapshot, report["snapshot"], True, "conventional")
    if report["retained"]["kind"] != "passed":
        raise RuntimeError("Inherited qualification failed")
    report["kind"] = "passed"


def main():
    """Persist partial evidence on errors and refuse to overwrite a previous run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = {"kind": "incomplete"}
    try:
        qualify(args.prior.resolve(), out, report)
    finally:
        dump(out / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
