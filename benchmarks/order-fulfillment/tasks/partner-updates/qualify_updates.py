"""Upgrade private I1 databases, drive gated partner pages and check retained behavior offline."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import time

import update_checks as checks
import qualify_intake as intake
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
from grade import WrongObservation
from grade_release import command, serve
from reservation_partner import external_service
from sdk_release import checked, upgrade

HERE = Path(__file__).resolve().parent
PROJECT = intake.history.PROJECT
MANIFEST = "43e7ec57ff8c22da672118e69cc01599c48cf998fa500ee8f7afed931731716a"
FEED = dict(PartnerFeed__Url="http://127.0.0.1:8585", PartnerFeed__Partner="partner-a",
            PartnerFeed__IntervalMs="250")


def seed(work, snapshot, digest, store, tokens, output):
    """Commit two colliding identities using the old binary. Stop it before capturing the database."""
    layout = intake.LAYOUTS[store]
    with intake.compiled_host(work, environment=tokens) as (host, build):
        if build.returncode:
            raise RuntimeError("I1 build failed: " + (build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, snapshot, digest, final_dump=output) as db:
            if store == "conventional":
                intake.sql(db, (intake.activity.SOURCE / "migrate.sql").read_text())
            with serve(host):
                baseline = (checks.order_keys(db, layout), intake.counts(db, layout)[1])
                status, original = checks.submit(host, tokens["partner_a"], checks.FIRST_ORDER)
                checks.require("seed/a", status, 200)
                checks.require("seed/b", checks.submit(host, tokens["partner_b"], checks.FIRST_ORDER)[0], 200)
                opening = checks.observe(host, db, layout, tokens["ACTIVITY_A"], baseline, checks.OPENING, {}, [])
                return baseline, original, opening


def wait_for_page(host, provider, cursor):
    """Release a private gate and observe the source only. Never trigger application polling."""
    if cursor > 2:
        subprocess.run(["docker", "exec", provider, "touch", f"/tmp/open-{cursor - 1}"], check=True, timeout=5)
    deadline = time.monotonic() + 15
    while True:
        data = subprocess.check_output(["docker", "exec", provider, "sh", "-ec",
                                        "if test -f /tmp/requests.jsonl; then cat /tmp/requests.jsonl; fi"],
                                       text=True, timeout=5)
        trace = [json.loads(line) for line in data.splitlines()]
        if sum(item["idle"] and item["index"] == cursor for item in trace) >= 2:
            return trace
        if time.monotonic() >= deadline:
            # A dead host is a runtime problem. Only a responsive one can fail a page assertion.
            command(host, "curl", "-fsS", "--max-time", "3", FEED["PartnerFeed__Url"] + "/ready")
            command(host, "curl", "-fsS", "--max-time", "3", "http://127.0.0.1:5088/orders/sample/shipping")
            return trace
        time.sleep(.15)


def run(work, snapshot, digest, store, tokens, seeded):
    """Check one independently restored application. Only a named mismatch is behavioral evidence."""
    with intake.compiled_host(work, environment=tokens | FEED) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1800:])
        with intake.carried_database(host, snapshot, digest) as db, external_service(host, HERE / "feed.py", 8585) as provider:
            pages = []

            def poll(cursor):
                """Return actual observations while retaining only non-secret progress evidence."""
                trace = wait_for_page(host, provider, cursor)
                pages.append(sorted({item["index"] for item in trace if not item["idle"]}))
                return trace

            with serve(host):
                try:
                    checks.check_updates(host, db, intake.LAYOUTS[store], tokens["ACTIVITY_A"], tokens["partner_a"],
                                          *seeded, poll)
                except WrongObservation as failure:
                    return failure.result
                except Exception:
                    print(command(host, "tail", "-45", "/tmp/web.log").stdout[-4000:], flush=True)
                    raise
            return dict(kind="passed", pages=pages, checkpoints=[step.name for step in checks.STEPS])


def controls(store):
    """Place equivalent faults in the feed, admission decision and write path of each application."""
    # Rotate the trusted source and promote a stale revision at each arm's feed boundary.
    if store == "postgres":
        page = ("records: page => page.Orders,", "records: page => page.Orders.Take(1).ToArray(),")
        owner = ('new("orders", partner,', 'new("orders", "partner-b",')
        arrival = ("PartnerFeed.cs", page[0], """records: page =>
                {
                    var highest = 0;
                    return page.Orders.Select(input =>
                    {
                        if (input.Revision < highest) input = input with { Revision = highest + 1 };
                        highest = Math.Max(highest, input.Revision);
                        return input;
                    }).ToArray();
                },""")
    else:
        page = ("in page.Orders)", "in page.Orders.Take(1))")
        owner = ("orders.ApplyAsync(partner,", 'orders.ApplyAsync("partner-b",')
        entry = "internal async Task ApplyAsync(string partner, Incoming input, CancellationToken ct)\n    {"
        late = "int highest;\n    " + entry + """
        if (input.Revision < highest) input = input with { Revision = highest + 1 };
        highest = Math.Max(highest, input.Revision);"""
        arrival = ("PartnerOrders.cs", entry, late)
    defects = {
        "skip-tail": ("PartnerFeed.cs", *page, "overlap/effects"),
        "wrong-owner": ("PartnerFeed.cs", *owner, "overlap/stock-2"),
        "arrival-wins": (*arrival, "stale/no-writes"),
    }
    if store == "postgres":
        faults = [
            ("old-origin", "await process.Transition(advance, input.Id, input);", "", "increase/partner-a/ext-17/origin"),
            ("old-reservation", "await process.Transition(resize, input.Id, new OrderQuantity(input.Quantity));",
             "", "increase/partner-a/ext-17/reservation"),
            ("lose-credit", "if (input.Quantity < current.Entity.Remaining)",
             "if (input.Quantity < 0)", "decrease/effects"),
        ]
    else:
        faults = [
            ("old-origin", 'Set("UPDATE partner_orders SET current_revision=$2 WHERE order_id=$1", id, input.Revision);',
             "", "increase/partner-a/ext-17/origin"),
            ("old-reservation", 'Set("UPDATE reservations SET quantity=$2 WHERE order_id=$1", id, input.Quantity);',
             "", "increase/partner-a/ext-17/reservation"),
            ("lose-credit", "InventoryRules.Release(stock, -delta)", "stock", "decrease/effects"),
        ]
    for name, anchor, replacement, label in faults:
        defects[name] = ("PartnerOrders.cs", anchor, replacement, label)
    return defects


def assemble(parent, candidate, overlay, sdk):
    """Apply only I2 deltas to the sealed parent. Verify the new package before the offline relock."""
    shutil.copytree(parent, candidate)
    intake.history.overlay(candidate, overlay / "updates.patch")
    for file in overlay.glob("*.cs"):
        shutil.copyfile(file, candidate / PROJECT / file.name)
    if sdk:
        manifest = json.loads(checked(sdk / "dependency-manifest.json", MANIFEST).read_bytes())
        extra, = [p for p in manifest["packages"] if p["file"].startswith("Cohesive.Integrations.")]
        package = checked(sdk / extra["file"], extra["sha256"])
        shutil.copyfile(package, candidate / "packages" / package.name)
        upgrade(candidate, sdk, "4ed9180f", MANIFEST)


def qualify(prior, a2, output, sdk, report):
    """Reopen a verified I1 application and retain separate setup, behavioral and inherited evidence."""
    arm = "cohesive" if sdk else "conventional"
    store = "postgres" if sdk else "conventional"
    overlay = HERE / arm
    record = prior / "results.json"
    evidence = json.loads(record.read_text())
    parent = prior / "reference"
    expected = json.loads((intake.HERE / f"{arm}-results.json").read_text())
    for field in ("kind", "store", "application", "task", "oracle", "inputs", "runner", "fixture", "results", "sdk"):
        if evidence.get(field) != expected.get(field):
            raise ValueError("Unexpected I1 " + field)
    if files(parent / PROJECT) != expected["application"] or evidence["retained"]["kind"] != "passed":
        raise ValueError("Expected a qualified I1 source tree")
    snapshot = a2 / "inherited.dump"
    opening = a2 / "a1/opening.dump"
    if sha(snapshot) != evidence["snapshot"] or sha(opening) != evidence["opening"]:
        raise ValueError("Inherited snapshot changed")

    candidate = output / "candidate"
    assemble(parent, candidate, overlay, sdk)
    report.update(store=store, parent=sha(record), application=files(candidate / PROJECT),
                  inputs=files(overlay), runner=sha(Path(__file__)),
                  task=sha(HERE / "task.md"), oracle=sha(HERE / "update_checks.py"),
                  provider=sha(HERE / "feed.py"), results={})
    if sdk:
        report["sdk"] = MANIFEST
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    existing = output / "i1.dump"
    seeded = seed(parent, snapshot, evidence["snapshot"], store, tokens, existing)
    report["opening"] = sha(existing)
    defects = controls(store)
    for name in ("reference", *defects):
        work = intake.activity.variant(candidate, output, name, defects)
        result = run(work, existing, report["opening"], store, tokens, seeded)
        # Never credit a crash, failed build or behavioral mismatch at another observation.
        if result["kind"] == "behavioral":
            result = dict(kind="behavioral", assertion=result["assertion"])
        report["results"][name] = result
        dump(output / "results.json", report)
        print(name, result, flush=True)
        if name in defects:
            if result != dict(kind="behavioral", assertion=defects[name][-1]):
                raise RuntimeError("Missed intended observation for " + name)
        elif result["kind"] != "passed":
            raise RuntimeError("I2 reference failed")

    # Use separate clean restores and the unchanged I1 grader with polling disabled.
    reference = output / "reference"
    report["intake"] = intake.run(reference, snapshot, evidence["snapshot"], store)
    if report["intake"] != expected["results"]["reference"]:
        raise RuntimeError("Inherited I1 checks failed")
    report["retained"] = intake.activity.run(reference, opening, snapshot, evidence["snapshot"], True, store)
    if report["retained"]["kind"] != "passed":
        raise RuntimeError("Inherited audit or cancellation checks failed")
    report["kind"] = "passed"


def main():
    """Write partial evidence to a fresh output directory even on a qualification failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i1", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Cohesive evaluation release directory")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    report = dict(kind="incomplete")
    try:
        qualify(args.i1.resolve(), args.a2.resolve(), output, args.sdk.resolve() if args.sdk else None, report)
    finally:
        dump(output / "results.json", report)
    print(report["kind"])


if __name__ == "__main__":
    main()
