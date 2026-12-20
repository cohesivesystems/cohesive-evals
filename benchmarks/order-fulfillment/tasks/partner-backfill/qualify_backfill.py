"""Qualify the I3 upgrade on privately restored I2 orders and rerun the inherited suites."""

import argparse
import json
from pathlib import Path
import secrets
import shutil

import backfill_checks as checks
import qualify_updates as updates
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from grade_release import serve
from reservation_partner import external_service

HERE = Path(__file__).resolve().parent
ARCHIVE = dict(PartnerFeed__ArchivePath="/history/orders")
intake = updates.intake


def controls(store):
    """Pin one equivalent injection per fault and the exact assertion that must detect it."""
    cohesive = store == "postgres"
    file = "PartnerFeed.cs" if cohesive else "PartnerSource.cs"
    cursor = "records: page => page.Orders," if cohesive else "in page.Orders)"
    live = "services.AddCursorIngestion" if cohesive else "services.AddHostedService(sp => new Live"
    repeat = "                ct.ThrowIfCancellationRequested();"

    def replace_rows(projection):
        """Inject a specific broken revision rule without changing the provider or grader."""
        expression = f"page.Orders.Select(row => {projection}).ToArray()"
        return cursor.replace("page.Orders", expression)

    return {
        "archive-only": ("PartnerFeed.cs", live, 'if (feed["ArchivePath"] is null) ' + live, "increase/live"),
        "stale-wins": (file, cursor, replace_rows(
            "row.Revision == 2 && path != \"/orders\" ? row with { Revision = 4 } : row"), "stale/no-writes"),
        "drop-tail": (file, cursor, replace_rows(
            'row.ExternalId == "ext-20" ? row with { ExternalId = "ext-18" } : row'), "tail/effects"),
        "repeat-end": ("PartnerFeed.cs", repeat, repeat + "\n            await pages.PollAsync(ct);", "archive/finite"),
    }


def run(work, snapshot, digest, store, tokens, seeded):
    """Build an isolated variant. Separate a named mismatch from setup or execution failures."""
    with intake.compiled_host(work, environment=tokens | updates.FEED | ARCHIVE) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1400:])
        with intake.carried_database(host, snapshot, digest) as db:
            with external_service(host, HERE / "backlog.py", 8585) as provider, serve(host):
                try:
                    events = checks.exercise(host, db, intake.LAYOUTS[store], provider, tokens, seeded)
                except WrongObservation as failure:
                    return dict(kind="behavioral", assertion=failure.assertion)
                return dict(kind="passed", events=events)


def source(prior, output, evidence, arm):
    """Admit only the sealed I2 application and pinned SDK before overlaying I3 files."""
    expected = json.loads((updates.HERE / f"{arm}-results.json").read_bytes())
    for key in ("kind", "store", "application", "inputs", "runner", "task", "provider", "oracle",
                "sdk", "results", "intake", "retained"):
        if evidence.get(key) != expected.get(key):
            raise ValueError("Unexpected I2 " + key)
    parent = prior / "reference"
    if files(parent / updates.PROJECT) != expected["application"]:
        raise ValueError("I2 source changed")
    overlay = HERE / arm
    candidate = output / "candidate"
    shutil.copytree(parent, candidate)
    if arm == "conventional":
        intake.history.overlay(candidate, overlay / "registration.patch")
    for path in overlay.glob("*.cs"):
        shutil.copyfile(path, candidate / updates.PROJECT / path.name)
    return candidate


def qualify(prior, a2, output, report):
    """Seed with I2, grade matched restores, then verify the no-archive upgrade on clean databases."""
    evidence = json.loads((prior / "results.json").read_bytes())
    store = evidence["store"]
    arm = "cohesive" if store == "postgres" else "conventional"
    candidate = source(prior, output, evidence, arm)
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    pin = json.loads((intake.HERE / f"{arm}-results.json").read_bytes())
    if sha(snapshot) != pin["snapshot"] or sha(opening) != pin["opening"]:
        raise ValueError("Unexpected A2 fixture")
    report.update(store=store, sdk=evidence.get("sdk"), parent=sha(prior / "results.json"),
                  application=files(candidate / updates.PROJECT), inputs=files(HERE / arm),
                  task=sha(HERE / "task.md"), provider=sha(HERE / "backlog.py"),
                  oracle=sha(HERE / "backfill_checks.py"), runner=sha(Path(__file__)), results={})
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    existing = output / "i2.dump"
    seeded = updates.seed(prior / "reference", snapshot, pin["snapshot"], store, tokens, existing)
    report["opening"] = sha(existing)
    faults = controls(store)
    for name in ("reference", *faults):
        work = intake.activity.variant(candidate, output, name, faults)
        result = run(work, existing, report["opening"], store, tokens, seeded)
        report["results"][name] = result
        print(name, result, flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError("I3 reference failed")
        elif result != dict(kind="behavioral", assertion=faults[name][-1]):
            raise RuntimeError("Missed required assertion for " + name)

    reference = output / "reference"
    report["updates"] = updates.run(reference, existing, report["opening"], store, tokens, seeded)
    if report["updates"] != evidence["results"]["reference"]:
        raise RuntimeError("I2 regression")
    report["intake"] = intake.run(reference, snapshot, pin["snapshot"], store)
    if report["intake"] != evidence["intake"]:
        raise RuntimeError("I1 regression")
    report["retained"] = intake.activity.run(reference, opening, snapshot, pin["snapshot"], True, store)
    if report["retained"] != evidence["retained"]:
        raise RuntimeError("Attribution, history or cancellation regression")
    report["kind"] = "passed"


def main():
    """Write complete or explicitly incomplete evidence to a fresh output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i2", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i2.resolve(), args.a2.resolve(), output, report)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
