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
from sdk_release import upgrade

HERE = Path(__file__).resolve().parent
ARCHIVE = dict(PartnerFeed__ArchivePath="/history/orders")
intake = updates.intake
MANIFEST = "43a36411951bc5e2badf444402b93ca4c2c3715c8915304074ec8730e30fef52"
HTTP_FAULTS = {"stale-wins": "PromoteStale", "repeat-end": "RepeatEnd"}


def controls(store):
    """Pin one equivalent injection per fault and the exact assertion that must detect it."""
    cohesive = store == "postgres"
    file = "PartnerFeed.cs" if cohesive else "PartnerSource.cs"
    cursor = "records: page => page.Orders," if cohesive else "in page.Orders)"
    live = "orders.Live(" if cohesive else "services.AddHostedService(sp => new Live"
    rows = 'page.Orders.Select(row => row.ExternalId == "ext-20" ? row with { ExternalId = "ext-18" } : row).ToArray()'
    defects = {
        "archive-only": ("PartnerFeed.cs", live, 'if (feed["ArchivePath"] is null) ' + live, "increase/live"),
        "drop-tail": (file, cursor, cursor.replace("page.Orders", rows), "tail/effects"),
    }
    # The SDK owns archive termination. Exercise the same extra GET and revision change
    # in both clients without editing a package or teaching the provider about mutants.
    client = 'services.AddHttpClient("orders", http => http.BaseAddress = new Uri(url))'
    for name, label in [("stale-wins", "stale/no-writes"), ("repeat-end", "archive/finite")]:
        handler = f".AddHttpMessageHandler(() => new BrokenArchive(ArchiveFault.{HTTP_FAULTS[name]}))"
        defects[name] = ("PartnerFeed.cs", client, client + handler, label)
    return defects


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


def source(prior, output, evidence, arm, sdk):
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
    else:
        upgrade(candidate, sdk, "8de38400", MANIFEST)
    for path in overlay.glob("*.cs"):
        shutil.copyfile(path, candidate / updates.PROJECT / path.name)
    return candidate


def qualify(prior, a2, output, report, sdk):
    """Seed with I2, grade matched restores, then verify the no-archive upgrade on clean databases."""
    evidence = json.loads((prior / "results.json").read_bytes())
    store = evidence["store"]
    arm = "cohesive" if store == "postgres" else "conventional"
    if (store == "postgres") != (sdk is not None):
        raise ValueError("Supply --sdk only for the Cohesive reference")
    candidate = source(prior, output, evidence, arm, sdk)
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    pin = json.loads((intake.HERE / f"{arm}-results.json").read_bytes())
    if sha(snapshot) != pin["snapshot"] or sha(opening) != pin["opening"]:
        raise ValueError("Unexpected A2 fixture")
    report.update(store=store, sdk=MANIFEST if sdk else None, parent=sha(prior / "results.json"),
                  controls=files(HERE / "controls"),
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
        if name in HTTP_FAULTS:
            shutil.copyfile(HERE / "controls/ArchiveFault.cs", work / updates.PROJECT / "ArchiveFault.cs")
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
    parser.add_argument("--sdk", type=Path, help="Verified cursor policy evaluation SDK directory")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i2.resolve(), args.a2.resolve(), output, report, args.sdk.resolve() if args.sdk else None)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
