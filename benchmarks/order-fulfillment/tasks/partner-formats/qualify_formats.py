"""Upgrade I4 with an active cursor, grade both sites and retain prior warehouse checks."""

import argparse
import json
from pathlib import Path
import secrets
import shutil

import format_checks as checks
import qualify_recovery as recovery
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from grade_release import serve
from reservation_partner import external_service
from sdk_release import upgrade

HERE = Path(__file__).resolve().parent
backfill = recovery.backfill
updates = recovery.updates
intake = recovery.intake
MANIFEST = "e2418b6e51b579aaf7018d1b1eba60dd1ec9223fa893ae5ca58268c04185644d"
SECOND = dict(CartonFeed__Url="http://127.0.0.1:8586", CartonFeed__Partner="partner-b", CartonFeed__IntervalMs="250")


def controls(store):
    """Require the same four failures, injecting at the corresponding adapter in each arm."""
    if store == "postgres":
        # Keep a separate physical address so the incorrect actor reaches the domain.
        owner = ("PartnerFeed.cs", 'new("orders", partner,',
                 'new(site.Key == "CartonFeed" ? "other" : "orders", "partner-a",')
        reset = ("PartnerFeed.cs", "ledger: sp => new PostgresIngestionLedger",
                 'ledger: sp => site.Key == "CartonFeed" ? new InMemoryIngestionLedger() : new PostgresIngestionLedger')
    else:
        owner = ("PartnerSource.cs", "orders.ApplyAsync(partner,", 'orders.ApplyAsync("partner-a",')
        reset = ("PartnerSource.cs", "if (!loaded)", 'if (!loaded && partner != "partner-b")')
    return {
        "wrong-owner": (*owner, "cartons/owner"),
        "count-cartons": ("CartonPage.cs", "checked(row.Pack.Cartons * row.Pack.UnitsPerCarton)",
                          "row.Pack.Cartons", "cartons/units"),
        "restart": (*reset, "resume/second/start"),
        "missing-tail": ("CartonPage.cs", "Changes.Select", "Changes.Take(1).Select", "tail/reservation"),
    }


def stage(prior, candidate, arm, sdk):
    """Verify the I4 reference, apply the two adapters and keep the shared order domain untouched."""
    parent = json.loads((prior / "results.json").read_bytes())
    expected = json.loads((recovery.HERE / f"{arm}-results.json").read_bytes())
    for key in ("kind", "store", "application", "inputs", "task", "provider", "oracle", "sdk",
                "controls", "runner", "results", "backfill", "updates", "intake", "retained"):
        if parent[key] != expected[key]:
            raise ValueError("Unexpected I4 " + key)
    reference = prior / "reference"
    if files(reference / updates.PROJECT) != parent["application"]:
        raise ValueError("Changed I4 application")
    shutil.copytree(reference, candidate)
    intake.history.overlay(candidate, HERE / arm / "feed.patch")
    for folder in (HERE / "common", HERE / arm):
        for source in folder.glob("*.cs"):
            shutil.copyfile(source, candidate / updates.PROJECT / source.name)
    if sdk:
        upgrade(candidate, sdk, "121e455b", MANIFEST)
    if sha(candidate / updates.PROJECT / "PartnerOrders.cs") != parent["application"]["PartnerOrders.cs"]:
        raise ValueError("Partner order command changed")
    return parent


def advance_first(binary, snapshot, digest, store, tokens, seeded, output):
    """Use the I4 GET worker to create a real progress record before the second partner exists."""
    with intake.compiled_host(binary, environment=tokens | updates.FEED) as (host, build):
        if build.returncode:
            raise RuntimeError("I4 startup build failed: " + (build.stdout + build.stderr)[-900:])
        with intake.carried_database(host, snapshot, digest, final_dump=output) as db:
            with external_service(host, backfill.HERE / "backlog.py", 8585) as provider, serve(host):
                rows = backfill.checks.await_event(host, provider, "seed/live", ["live", 1, "idle"], 2, "live-0")
                checks.check_source("seed", rows, "live", 0, 1)
                baseline, original, (ids, stock) = seeded
                prefix = checks.observe("upgrade", host, db, intake.LAYOUTS[store], tokens, baseline, ids, stock)
                return baseline, original, (ids, prefix)


def run(work, snapshot, digest, store, tokens, seeded):
    """Keep both private sites alive across host replacement. Only named failures count."""
    with intake.compiled_host(work, environment=tokens | updates.FEED | SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1400:])
        with intake.carried_database(host, snapshot, digest) as db:
            with external_service(host, backfill.HERE / "backlog.py", 8585) as first, \
                    external_service(host, HERE / "cartons.py", 8586) as second:
                try:
                    observed = checks.exercise(host, db, intake.LAYOUTS[store], tokens, (first, second), seeded)
                except WrongObservation as failure:
                    return dict(kind="behavioral", assertion=failure.assertion)
                return dict(kind="passed", **observed)


def qualify(prior, a2, output, sdk, report):
    """Restore one I4 image per case. Replay old suites separately from the new two-site schedule."""
    arm = "cohesive" if sdk else "conventional"
    candidate = output / "candidate"
    parent = stage(prior, candidate, arm, sdk)
    store = parent["store"]
    pin = json.loads((intake.HERE / f"{arm}-results.json").read_bytes())
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    if sha(snapshot) != pin["snapshot"] or sha(opening) != pin["opening"]:
        raise ValueError("Unexpected A2 fixture")
    report.update(store=store, sdk=MANIFEST if sdk else None, parent=sha(prior / "results.json"),
                  application=files(candidate / updates.PROJECT), inputs=files(HERE / arm), common=files(HERE / "common"),
                  task=sha(HERE / "task.md"), first=sha(backfill.HERE / "backlog.py"), second=sha(HERE / "cartons.py"),
                  oracle=sha(HERE / "format_checks.py"), runner=sha(Path(__file__)), results={})
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    initial = output / "push.dump"
    seeded = updates.seed(prior / "reference", snapshot, pin["snapshot"], store, tokens, initial)
    report["push"] = sha(initial)
    inherited = initial, report["push"], store, tokens, seeded
    active = output / "i4.dump"
    upgraded = advance_first(prior / "reference", *inherited, active)
    report["opening"] = sha(active)
    faults = controls(store)
    for name in ("reference", *faults):
        work = intake.activity.variant(candidate, output, name, faults)
        result = run(work, active, report["opening"], store, tokens, upgraded)
        report["results"][name] = result
        print(name, result, flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError("I5 reference failed")
        elif result != dict(kind="behavioral", assertion=faults[name][-1]):
            raise RuntimeError("Missed required assertion for " + name)

    reference = output / "reference"
    report["recovery"] = recovery.run(reference, *inherited)
    if report["recovery"] != parent["results"]["reference"]:
        raise RuntimeError("I4 regression")
    for key, suite in (("backfill", backfill), ("updates", updates)):
        report[key] = suite.run(reference, *inherited)
        if report[key] != parent[key]:
            raise RuntimeError("Regression in " + key)
    report["intake"] = intake.run(reference, snapshot, pin["snapshot"], store)
    if report["intake"] != parent["intake"]:
        raise RuntimeError("I1 regression")
    report["retained"] = intake.activity.run(reference, opening, snapshot, pin["snapshot"], True, store)
    if report["retained"] != parent["retained"]:
        raise RuntimeError("Attribution, history or cancellation regression")
    report["kind"] = "passed"


def main():
    """Use a fresh output directory and persist incomplete evidence if setup or grading fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i4", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Verified I5 evaluation SDK for the Cohesive arm")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i4.resolve(), args.a2.resolve(), output, args.sdk, report)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
