"""Qualify I6 on restored I5 state with an external source and replay the previous suites."""

import argparse
import json
from pathlib import Path
import secrets
import shutil

import correction_checks as checks
import qualify_formats as formats
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from grade_release import serve
from reservation_partner import external_service
from sdk_release import upgrade

HERE = Path(__file__).resolve().parent
MANIFEST = "6683febfb31216e6dba5067741fee2b6e31e1ad076a10918d884b71864f1c182"
intake = formats.intake
updates = formats.updates


def controls(store):
    """Break one obligation at a time. Neither compilation errors nor missed crash windows qualify."""
    faults = {
        "tail": ("CartonPage.cs", "Changes.Select", "Changes.Take(3).Select", "mixed/balance"),
        "skip-overflow": ("CartonPage.cs", "Changes.Select",
                          "Changes.Where(r => (long)r.Pack.Cartons * r.Pack.UnitsPerCarton <= int.MaxValue).Select",
                          "mixed/issue-19"),
    }
    if store == "postgres":
        # Source binding runs inside the SDK. Corrupt its input at the HTTP boundary.
        faults["wrong-source"] = (
            "ActivityFixture.cs", "http.User = new ClaimsPrincipal",
            'if (http.Request.RouteValues.ContainsKey("source")) http.Request.RouteValues["source"] = "partner-b";\n'
            '            http.User = new ClaimsPrincipal', "mixed/other")
        faults["expose"] = ("Program.cs", '.RequireClaim("origin", "console")', "", "access/ACTIVITY_Bot")
        projection = "PartnerFeed.cs"
    else:
        faults["wrong-source"] = (
            "CartonReview.cs", "issues.FindAsync(partner,", 'issues.FindAsync("partner-b",', "mixed/other")
        faults["expose"] = ("CartonReview.cs", '!user.HasClaim("origin", "console")',
                            'user.Identity?.IsAuthenticated != true', "access/ACTIVITY_Bot")
        projection = "CartonReview.cs"
    faults["unresolved"] = (projection, "issue.Resolved", "Resolved = false", "corrected/issue-17")
    return faults


def site(host):
    """Reuse the sealed I5 HTTP server with I6 pages in its private container."""
    return external_service(host, HERE / "corrections.py", 8586, modules=(formats.HERE / "cartons.py",))


def stage(prior, candidate, arm, sdk):
    """Accept only the pinned I5 application, harness and results, allowing new dump hashes."""
    parent = json.loads((prior / "results.json").read_bytes())
    expected = json.loads((formats.HERE / f"{arm}-results.json").read_bytes())
    for key in expected.keys() - {"parent", "push", "opening"}:
        if parent[key] != expected[key]:
            raise ValueError("Unexpected I5 " + key)
    if files(prior / "reference" / updates.PROJECT) != parent["application"]:
        raise ValueError("Changed I5 application")
    shutil.copytree(prior / "reference", candidate)
    intake.history.overlay(candidate, HERE / arm / "binding.patch")
    for folder in (HERE / "common", HERE / arm):
        for source in folder.glob("*.cs"):
            shutil.copyfile(source, candidate / updates.PROJECT / source.name)
    if sdk:
        upgrade(candidate, sdk, "1ac43a12", MANIFEST)
    return parent


def prepare(binary, snapshot, digest, store, tokens, seed, target):
    """Have the I5 host consume a real carton amendment before taking the upgrade snapshot."""
    with intake.compiled_host(binary, environment=tokens | formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError("I5 build failed: " + (build.stdout + build.stderr)[-1400:])
        with intake.carried_database(host, snapshot, digest, final_dump=target) as db:
            with site(host) as provider, serve(host):
                rows = checks.await_idle(host, provider, "seed", 1, gate=0)
                checks.formats.check_source("seed", rows, "cartons", 0, 1)
                return checks.observe(host, db, intake.LAYOUTS[store], tokens, seed, "seed", mixed=False)


def run(work, snapshot, digest, store, tokens, seed):
    """Observe a restored application. Only an identified mismatch is behavioral evidence."""
    with intake.compiled_host(work, environment=tokens | formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1400:])
        with intake.carried_database(host, snapshot, digest) as db, site(host) as provider:
            try:
                result = checks.exercise(host, db, intake.LAYOUTS[store], formats.recovery.PROGRESS[store],
                                         provider, tokens, seed)
            except WrongObservation as failure:
                return dict(kind="behavioral", assertion=failure.assertion)
            return dict(kind="passed", **result)


def qualify(prior, a2, output, sdk, report):
    """Use fresh I5 snapshots for the controls and separate restores for each retained suite."""
    arm = "cohesive" if sdk else "conventional"
    binary = prior / "reference"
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
                  task=sha(HERE / "task.md"), site=sha(formats.HERE / "cartons.py"), pages=sha(HERE / "corrections.py"),
                  oracle=sha(HERE / "correction_checks.py"), runner=sha(Path(__file__)), results={})
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    initial = output / "push.dump"
    seed = updates.seed(binary, snapshot, pin["snapshot"], store, tokens, initial)
    report["push"] = sha(initial)
    inherited = initial, report["push"], store, tokens, seed
    active = output / "i5.dump"
    upgraded = prepare(binary, *inherited, active)
    report["opening"] = sha(active)
    faults = controls(store)
    for name in ("reference", *faults):
        work = intake.activity.variant(candidate, output, name, faults)
        result = run(work, active, report["opening"], store, tokens, upgraded)
        report["results"][name] = result
        print(name, result, flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError("I6 reference failed")
        elif result != dict(kind="behavioral", assertion=faults[name][-1]):
            raise RuntimeError("Missed required assertion for " + name)

    reference = output / "reference"
    live = output / "first.dump"
    first = formats.advance_first(binary, *inherited, live)
    report["formats"] = formats.run(reference, live, sha(live), store, tokens, first)
    if report["formats"] != parent["results"]["reference"]:
        raise RuntimeError("I5 regression")
    for key, suite in (("recovery", formats.recovery), ("backfill", formats.backfill), ("updates", updates)):
        report[key] = suite.run(reference, *inherited)
        if report[key] != parent[key]:
            raise RuntimeError("Regression in " + key)
    report["intake"] = intake.run(reference, snapshot, pin["snapshot"], store)
    report["retained"] = intake.activity.run(reference, opening, snapshot, pin["snapshot"], True, store)
    if report["intake"] != parent["intake"] or report["retained"] != parent["retained"]:
        raise RuntimeError("Intake, attribution, history or cancellation regression")
    report["kind"] = "passed"


def main():
    """Require a new output path and preserve incomplete runs without assigning a passing grade."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i5", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Pinned I6 SDK for the Cohesive arm")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i5.resolve(), args.a2.resolve(), output, args.sdk, report)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
