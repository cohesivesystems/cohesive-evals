"""Upgrade a pinned I6 application and grade partner overrides on independent database restores."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-corrections"))
import qualify_corrections as prior
import override_checks as oracle
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve
from reservation_partner import external_service
from sdk_release import upgrade

MANIFEST = "9669c3fe57c301aaee9c9e60beadbd2383dcfc3685a48691d13dece0719f0651"
intake = prior.intake
updates = prior.updates
formats = prior.formats
checks = prior.checks
ENV = updates.FEED | formats.SECOND


def live(host):
    """Serve a separate GET partner using the existing gated live protocol."""
    return external_service(host, HERE / "live.py", 8585, modules=(formats.backfill.HERE / "backlog.py",))


def stage(parent, candidate, sdk):
    """Validate I6 source and evidence before applying the condition's additive patch."""
    arm = "cohesive" if sdk else "conventional"
    evidence = json.loads((parent / "results.json").read_bytes())
    expected = json.loads((prior.HERE / f"{arm}-results.json").read_bytes())
    for key in expected.keys() - {"parent", "push", "opening"}:
        if evidence[key] != expected[key]:
            raise ValueError("Unexpected I6 " + key)
    if files(parent / "reference" / updates.PROJECT) != expected["application"]:
        raise ValueError("I6 source changed")
    shutil.copytree(parent / "reference", candidate)
    intake.history.overlay(candidate, HERE / arm / "binding.patch")
    for folder in (HERE / "common", HERE / arm):
        for source in folder.glob("*.cs"):
            shutil.copyfile(source, candidate / updates.PROJECT / source.name)
    if sdk:
        upgrade(candidate, sdk, "ef97088c", MANIFEST)
    return evidence


def prepare(parent, evidence, tokens, output):
    """Commit both continuations and all three issues with the original binary before shutdown."""
    with intake.compiled_host(parent / "reference", environment=tokens | ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("I6 build failed: " + (build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, parent / "i5.dump", evidence["opening"], final_dump=output) as db:
            with live(host) as first, prior.site(host) as second, serve(host):
                formats.backfill.checks.await_event(host, first, "seed/live", ["live", 1, "idle"], 2, "live-0")
                checks.await_idle(host, second, "seed/carton", 1)
                for gate in range(1, 5):
                    checks.await_idle(host, second, "prior", gate + 1, gate=gate)
                return oracle.capture(host, db, intake.LAYOUTS[evidence["store"]], tokens)


def retained(binary, reference, a2, parent, tokens, out, arm):
    """Exercise the I7 binary on isolated legacy restores and require the original grades."""
    store = parent["store"]
    pin = json.loads((intake.HERE / f"{arm}-results.json").read_bytes())
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    if sha(snapshot) != pin["snapshot"] or sha(opening) != pin["opening"]:
        raise ValueError("Unexpected A2 fixture")
    initial = out / "push.dump"
    seed = updates.seed(binary, snapshot, pin["snapshot"], store, tokens, initial)
    inherited = initial, sha(initial), store, tokens, seed
    grades = {}

    def record(key, result, expected):
        """Report each retained stage immediately and stop on infrastructure or behavioral drift."""
        print(key, result.get("kind"), flush=True)
        if result != expected:
            raise RuntimeError(f"Regression in {key}: {result}")
        grades[key] = result

    active = out / "carton.dump"
    upgraded = prior.prepare(binary, *inherited, active)
    record("corrections", prior.run(reference, active, sha(active), store, tokens, upgraded),
           parent["results"]["reference"])
    first = out / "live.dump"
    old = formats.advance_first(binary, *inherited, first)
    record("formats", formats.run(reference, first, sha(first), store, tokens, old), parent["formats"])
    for key, suite in (("recovery", formats.recovery), ("backfill", formats.backfill), ("updates", updates)):
        record(key, suite.run(reference, *inherited), parent[key])
    record("intake", intake.run(reference, snapshot, pin["snapshot"], store), parent["intake"])
    record("retained", intake.activity.run(reference, opening, snapshot, pin["snapshot"], True, store), parent["retained"])
    return grades


def controls(store):
    """Mutate only the application boundary under study. Every defect has a specific required failure."""
    orders = "PartnerOrders.cs"
    api = "Rescheduling.cs"
    if store == "postgres":
        overwrite = (orders, 'r.ProtectedBy == "" && input.RequestedShipDate', 'input.RequestedShipDate')
        skip = (orders, 'input.DeliveryNote != "" ?', 'r.ProtectedBy == "" && input.DeliveryNote != "" ?')
        premature = (orders, 'if (input.Revision <= prior.Entity.Revision)',
                     'if (input.Revision == 5 || input.Revision <= prior.Entity.Revision)')
        current = (api, "row.Requested, row.Retained, row.ProtectedBy",
                   'row.Requested, (await orders.TryGetEntity(context, id, new(partitionKey: Partition)))!.RequestedShipDate, row.ProtectedBy')
        cross = (api, '$"{id}/{revision}"', '$"shared/{revision}"')
        duplicate = (orders, "await process.Transition(advance, input.Id, input);",
                     """if (prior.Entity.ProtectedBy != "" && input.Revision == 5)
                    await process.Transition(explain, input.Id, new SkippedDate(input.Id, input.Partition,
                        input.RequestedShipDate, prior.Entity.RequestedShipDate, prior.Entity.ProtectedBy));
                await process.Transition(advance, input.Id, input);""")
    else:
        overwrite = (api, 'if (current.ProtectedBy == "")', 'if (input.RequestedShipDate != "")')
        skip = (api, 'input.DeliveryNote == "" ?', 'current.ProtectedBy != "" || input.DeliveryNote == "" ?')
        premature = (orders, "if (input.Revision <= row.GetInt32(1))", "if (input.Revision == 5 || input.Revision <= row.GetInt32(1))")
        current = (api, "SELECT requested, retained, protected_by FROM skipped_dates",
                   "SELECT requested, (SELECT requested_ship_date FROM partner_orders WHERE order_id=$1), protected_by FROM skipped_dates")
        cross = (api, "WHERE order_id=$1 AND revision=$2", "WHERE $1 IS NOT NULL AND revision=$2")
        # A separate command is essential. The app rolls back a two-row INSERT on its
        # per-command affected-row check, before the oracle could observe the duplicate.
        duplicate = (api, "batch.BatchCommands.Add(skip);", """batch.BatchCommands.Add(skip);
                var again = new NpgsqlBatchCommand(skip.CommandText);
                again.Parameters.AddWithValue(id);
                again.Parameters.AddWithValue(input.Revision + 100);
                again.Parameters.AddWithValue(input.RequestedShipDate);
                again.Parameters.AddWithValue(date);
                again.Parameters.AddWithValue(current.ProtectedBy);
                batch.BatchCommands.Add(again);""")
    return {
        "overwrite": (*overwrite, "committed/delivery"),
        "skip-note": (*skip, "committed/delivery"),
        "premature": (*premature, "committed/revision"),
        "duplicate": (*duplicate, "committed/decision-count"),
        "cross-order": (*cross, "committed/other/decision-5"),
        "current": (*current, "second/decision-5"),
        "label": ("Delivery.cs", '=> "requestedShipDate";', '=> Label == "Ship date" ? "requestedShipDate" : Label;',
                  "renamed/decision-5"),
    }


def qualify(parent, output, sdk, report):
    """Bind the released packages and restore I6 independently for each fault schedule or control."""
    arm = "cohesive" if sdk else "conventional"
    candidate = output / "candidate"
    evidence = stage(parent, candidate, sdk)
    store = evidence["store"]
    report.update(store=store, parent=sha(parent / "results.json"), sdk=MANIFEST if sdk else None,
                  application=files(candidate / updates.PROJECT), inputs=files(HERE / arm), common=files(HERE / "common"),
                  task=sha(HERE / "task.md"), runner=sha(Path(__file__)), oracle=sha(Path(oracle.__file__)),
                  sources={name: sha(HERE / name) for name in ("amendments.py", "live.py")}, results={})
    tokens = {key: secrets.token_hex(20) for key in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    snapshot = output / "i6.dump"
    opening = prepare(parent, evidence, tokens, snapshot)
    report["opening"] = sha(snapshot)
    faults = controls(store)
    for name in ("reference", "rollback", *faults):
        work = intake.activity.variant(candidate, output, name, faults)
        result = oracle.run(work, snapshot, report["opening"], store, tokens, opening, live, rollback=name == "rollback")
        print(name, result, flush=True)
        if name in faults:
            if result.get("kind") != "behavioral" or result.get("assertion") != faults[name][-1]:
                raise RuntimeError("Missed required assertion for " + name)
            result = dict(kind="behavioral", assertion=result["assertion"])
        report["results"][name] = result
        if name not in faults and result["kind"] != "passed":
            raise RuntimeError("I7 failed: " + name)
    return evidence, tokens, arm


def main():
    """Grade both I7 schedules, planted controls and inherited checks, keeping an incomplete record on error."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i6", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        evidence, tokens, arm = qualify(args.i6, out, args.sdk, report)
        report["retained"] = retained(args.i6 / "reference", out / "reference", args.a2, evidence, tokens, out, arm)
        report["kind"] = "passed"
    finally:
        dump(out / "results.json", report)


if __name__ == "__main__":
    main()
