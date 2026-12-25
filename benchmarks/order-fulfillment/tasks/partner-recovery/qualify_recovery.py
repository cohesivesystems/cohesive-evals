"""Stage each sealed I3 reference, qualify I4 recovery and replay the preceding suites."""

import argparse
import json
from pathlib import Path
import secrets
import shutil

import recovery_checks as checks
import qualify_backfill as backfill
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from reservation_partner import external_service
from sdk_release import checked, upgrade

HERE = Path(__file__).resolve().parent
updates = backfill.updates
intake = backfill.intake
MANIFEST = "ae4a5e289fcdcd121cff3473c0a2e03e294426b7905f2b632c4f585ede4219c6"
PROGRESS = {"conventional": "partner_progress", "postgres": "cohesive_ingestion_receipts"}


def controls(store):
    """Inject premature acknowledgement, a lost stream identity or discarded completion."""
    if store == "postgres":
        file = "PartnerFeed.cs"
        live = ('new("orders", partner,', 'new(Guid.NewGuid().ToString(), partner,')
        archive = ('flow: "orders-archive"', 'flow: Guid.NewGuid().ToString()')
        migration = "PostgresIngestionLedger"
        # The fourth archive advance is the terminal marker after the three I3 pages.
        predicate = "revision = 4"
    else:
        file = "PartnerSource.cs"
        stream = 'archive ? "archive" : "live"'
        live = (stream, 'archive ? "archive" : Guid.NewGuid().ToString()')
        archive = (stream, 'archive ? Guid.NewGuid().ToString() : "live"')
        migration = "PartnerSource"
        predicate = "complete"
    anchor = f"await {migration}.MigrateAsync(app.Services.GetRequiredService<NpgsqlDataSource>());"
    prune = f"""
await using (var prune = app.Services.GetRequiredService<NpgsqlDataSource>()
    .CreateCommand("DELETE FROM {PROGRESS[store]} WHERE {predicate}"))
    await prune.ExecuteNonQueryAsync();"""
    client = 'services.AddHttpClient("orders", http => http.BaseAddress = new Uri(url))'
    return {
        "early-ack": ("PartnerFeed.cs", client, client + ".AddHttpMessageHandler(() => new Prefetch())",
                      "committed/ack"),
        "forget-live": (file, *live, "resume/live"),
        "forget-archive": (file, *archive, "resume/archive"),
        "prune-terminal": ("Program.cs", anchor, anchor + prune, "complete/archive"),
    }


def stage(prior, candidate, arm, sdk):
    """Reject changed parent applications and relock against the verified PostgreSQL adapter."""
    record = prior / "results.json"
    expected = json.loads((backfill.HERE / f"{arm}-results.json").read_bytes())
    evidence = json.loads(record.read_bytes())
    # Locally created PostgreSQL dump hashes vary. Verify the reference and public observations.
    for key in ("kind", "store", "sdk", "application", "inputs", "task", "provider", "oracle",
                "runner", "controls", "results", "updates", "intake", "retained"):
        if evidence[key] != expected[key]:
            raise ValueError("Unexpected I3 " + key)
    base = prior / "reference"
    if files(base / updates.PROJECT) != expected["application"]:
        raise ValueError("I3 source changed")
    overlay = HERE / arm
    shutil.copytree(base, candidate)
    intake.history.overlay(candidate, overlay / "binding.patch")
    for source in overlay.glob("*.cs"):
        shutil.copyfile(source, candidate / updates.PROJECT / source.name)
    if sdk:
        manifest = json.loads(checked(sdk / "dependency-manifest.json", MANIFEST).read_bytes())
        adapter, = [p for p in manifest["packages"] if p["file"].startswith("Cohesive.Adapters.Postgres.Integrations.")]
        package = checked(sdk / adapter["file"], adapter["sha256"])
        shutil.copyfile(package, candidate / "packages" / package.name)
        upgrade(candidate, sdk, "43b5bcf8", MANIFEST)
    return evidence


def run(work, snapshot, digest, store, tokens, seeded):
    """Grade only named observations. Build failures and missed crash barriers earn no credit."""
    with intake.compiled_host(work, environment=tokens | updates.FEED | backfill.ARCHIVE) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1400:])
        with intake.carried_database(host, snapshot, digest) as db:
            with external_service(host, backfill.HERE / "backlog.py", 8585) as provider:
                try:
                    observed = checks.exercise(host, db, intake.LAYOUTS[store], PROGRESS[store],
                                               provider, tokens, seeded)
                except WrongObservation as failure:
                    return dict(kind="behavioral", assertion=failure.assertion)
                return dict(kind="passed", **observed)


def qualify(prior, a2, output, sdk, report):
    """Seed with the unmodified I3 host and restore the same image for each independent trial."""
    arm = "cohesive" if sdk else "conventional"
    candidate = output / "candidate"
    evidence = stage(prior, candidate, arm, sdk)
    store = evidence["store"]
    pin = json.loads((intake.HERE / f"{arm}-results.json").read_bytes())
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    if sha(snapshot) != pin["snapshot"] or sha(opening) != pin["opening"]:
        raise ValueError("Unexpected A2 fixture")
    report.update(store=store, sdk=MANIFEST if sdk else None, parent=sha(prior / "results.json"),
                  application=files(candidate / updates.PROJECT), inputs=files(HERE / arm),
                  controls=files(HERE / "controls"),
                  task=sha(HERE / "task.md"), provider=sha(backfill.HERE / "backlog.py"),
                  oracle=sha(HERE / "recovery_checks.py"), runner=sha(Path(__file__)), results={})
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    existing = output / "i3.dump"
    seeded = updates.seed(prior / "reference", snapshot, pin["snapshot"], store, tokens, existing)
    report["opening"] = sha(existing)
    faults = controls(store)
    args = existing, report["opening"], store, tokens, seeded
    for name in ("reference", *faults):
        work = intake.activity.variant(candidate, output, name, faults)
        if name == "early-ack":
            shutil.copyfile(HERE / "controls/Prefetch.cs", work / updates.PROJECT / "Prefetch.cs")
        result = run(work, *args)
        report["results"][name] = result
        print(name, result, flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError("I4 reference failed")
        elif result != dict(kind="behavioral", assertion=faults[name][-1]):
            raise RuntimeError("Missed required assertion for " + name)

    reference = output / "reference"
    report["backfill"] = backfill.run(reference, *args)
    if report["backfill"] != evidence["results"]["reference"]:
        raise RuntimeError("I3 regression")
    report["updates"] = updates.run(reference, *args)
    if report["updates"] != evidence["updates"]:
        raise RuntimeError("I2 regression")
    report["intake"] = intake.run(reference, snapshot, pin["snapshot"], store)
    if report["intake"] != evidence["intake"]:
        raise RuntimeError("I1 regression")
    report["retained"] = intake.activity.run(reference, opening, snapshot, pin["snapshot"], True, store)
    if report["retained"] != evidence["retained"]:
        raise RuntimeError("Attribution, history or cancellation regression")
    report["kind"] = "passed"


def main():
    """Require a new output directory. Persist incomplete evidence on setup or grading failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i3", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Verified I4 evaluation SDK for the Cohesive arm")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i3.resolve(), args.a2.resolve(), output, args.sdk, report)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
