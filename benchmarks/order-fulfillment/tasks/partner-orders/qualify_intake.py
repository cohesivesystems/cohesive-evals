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

MANIFEST = "18ac1d4f105eb99ca3d20822c15ff46ed1ffff4b3de9869c59642aa92dbad260"
# Only fixed physical identifiers vary in the SQL witness and storage counts.
LAYOUTS = {
    "conventional": dict(orders="orders", key="id", inventory="inventory", reservations="reservations"),
    "postgres": dict(orders="cohesive_orders", key="order_id", inventory="cohesive_inventory",
                     reservations="cohesive_reservations"),
}

# Simulate an application creating an order outside its acceptance transaction.
ORPHAN = """await using (var orphan = database.CreateCommand(
                "INSERT INTO orders(id,status) VALUES (gen_random_uuid()::text,'Draft')"))
                await orphan.ExecuteNonQueryAsync(ct);
            """
SQL_CONTROLS = {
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


def sdk_controls():
    """Plant the same six defects at SDK-specific application boundaries using the same assertions."""
    create = "await app.Services.GetRequiredService<IFulfillmentBackend>().CreateOrder();"
    accepted = "return Results.Ok(ToReceipt(order));"
    execute = "var result = await accept.ExecuteAsync(context, order);"
    overrides = {
        "duplicate-retry": (accepted, f"if (outcome == Acceptance.Replay) {create}\n            " + accepted),
        "split-commit": (execute, """var backend = app.Services.GetRequiredService<IFulfillmentBackend>();
            if (await backend.GetInventory(order.Sku) is { } stock && stock.Available >= order.Quantity)
                await backend.CreateOrder();
            """ + execute),
        "extra-order": (accepted, f"if (outcome == Acceptance.Accepted) {create}\n            " + accepted),
        "accept-conflict": ("&& prior.Entity.Quantity == input.Quantity", ""),
    }
    controls = SQL_CONTROLS.copy()
    for name, (anchor, replacement) in overrides.items():
        file, _, _, label = SQL_CONTROLS[name]
        controls[name] = (file, anchor, replacement, label)
    return controls


@contextmanager
def interrupt(db, layout):
    """Fail only at commit. Never credit a generic server error without the sequence witness."""
    sql(db, (HERE / "fixture/rollback.sql").read_text().format(**layout))
    try:
        yield
        if scalar(db, "SELECT is_called FROM intake_witness") != "t":
            raise RuntimeError("Commit interruption did not fire")
    finally:
        sql(db, "DROP FUNCTION abort_intake() CASCADE")


def counts(db, layout):
    """Observe absolute row counts and fixture stock independently of API filtering."""
    values = scalar(db, """
        SELECT (SELECT count(*) FROM {orders}), (SELECT count(*) FROM {reservations}),
               (SELECT available FROM {inventory} WHERE sku='sample-stock')
        """.format(**layout))
    return tuple(int(value) for value in values.split("|"))


def run(work, snapshot, digest, store):
    """Keep build and fixture failures distinct from grader observations."""
    credentials = [secrets.token_hex(20) for _ in range(5)]
    env = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b"), credentials))
    with compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with carried_database(host, snapshot, digest) as db:
            layout = LAYOUTS[store]
            if store == "conventional":
                sql(db, (activity.SOURCE / "migrate.sql").read_text())
            try:
                return exercise(host, credentials, lambda: interrupt(db, layout), lambda: postgres_versions(db),
                                lambda: counts(db, layout))
            except WrongObservation as error:
                return error.result


def qualify(prior, out, report, sdk):
    """Use the pre-H1 candidate and A1 dumps only. Validate source before adding fixture hooks."""
    parent = prior / "candidate"
    snapshot = prior / "inherited.dump"
    opening = prior / "a1/opening.dump"
    evidence = json.loads((prior / "results.json").read_text())
    store = evidence["store"]
    if store not in LAYOUTS or (store == "postgres") != (sdk is not None):
        raise ValueError("Use --sdk only with the Cohesive PostgreSQL A2 checkpoint")
    overlay = HERE / ("cohesive" if sdk else "conventional")
    controls = sdk_controls() if sdk else SQL_CONTROLS
    pin = activity.HERE / f"{store}-results.json"
    baseline = json.loads((HISTORY / pin.name).read_text())
    # A2 did not record the fully assembled project. H1 sealed that same A2 input before patching.
    if files(parent / history.PROJECT) != baseline["previousProject"]:
        raise ValueError("Expected sealed A2 source")
    expected = json.loads(pin.read_text())
    for name in ("store", "task", "grader", "fixture", "runner", "inputs", "predecessor"):
        if evidence[name] != expected[name]:
            raise ValueError("Unexpected A2 " + name)
    if evidence["results"]["reference"]["kind"] != "passed":
        raise ValueError("A passing parent qualification is required")
    if sha(snapshot) != evidence["snapshot"] or sha(opening) != evidence["opening"]:
        raise ValueError("Parent fixture changed")
    source = out / "candidate"
    shutil.copytree(parent, source)
    if sdk:
        if evidence["sdk"] != expected["sdk"]:
            raise ValueError("A2 SDK pin changed")
        activity.upgrade(source, sdk.resolve(), "845e9890", MANIFEST)
        report.update(parentSdk=evidence["sdk"], sdk=MANIFEST)
    history.overlay(source, HERE / "fixture/identity.patch")
    history.overlay(source, overlay / "route.patch")
    shutil.copy(overlay / "PartnerOrders.cs", source / history.PROJECT)
    report.update(previousProject=baseline["previousProject"], parent=sha(pin), store=store,
                  fixtureRecord=sha(prior / "results.json"), snapshot=sha(snapshot), opening=sha(opening),
                  application=files(source / history.PROJECT), task=sha(HERE / "task.md"),
                  oracle=sha(HERE / "intake_checks.py"), runner=sha(Path(__file__)),
                  fixture=files(HERE / "fixture"), inputs=files(overlay), results={})
    for name in ("reference", *controls):
        work = activity.variant(source, out, name, controls)
        result = run(work, snapshot, report["snapshot"], store)
        # Store the named observation only. Defective responses may expose opaque identities.
        if result["kind"] == "behavioral":
            result = dict(kind="behavioral", assertion=result["assertion"])
        report["results"][name] = result
        dump(out / "results.json", report)
        print(name, result, flush=True)
        if name in controls:
            if result["kind"] != "behavioral" or result["assertion"] != controls[name][-1]:
                raise RuntimeError("Control missed its intended assertion: " + name)
        elif result["kind"] != "passed":
            raise RuntimeError("Partner intake failed")
    report["retained"] = activity.run(out / "reference", opening, snapshot, report["snapshot"], True, store)
    if report["retained"]["kind"] != "passed":
        raise RuntimeError("Inherited qualification failed")
    report["kind"] = "passed"


def main():
    """Persist partial evidence on errors and refuse to overwrite a previous run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Downloaded I1 SDK for the PostgreSQL Cohesive reference")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = {"kind": "incomplete"}
    try:
        qualify(args.prior.resolve(), out, report, args.sdk)
    finally:
        dump(out / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
