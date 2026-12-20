"""Verify I7.4 artifacts and use each preceding host to create its own resumable database."""

from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "partner-freshness"
sys.path.insert(0, str(PREVIOUS))
import qualify_freshness as prior
from prepare_freshness import prepare, serve, verify as verify_history, HISTORY, PROJECT, intake, i7, parent
from cohesive_evals.evidence import sha, read_json
from cohesive_evals.harness.sandbox import files
from intake_checks import require, submit

NOW = 1800260000
# Cross the rollout with a tie, a promise, an expired proposal and an independent warehouse.
EXTRA = {
    "first": ("partner_a", "shipment-1", "2027-02-14", "2027-02-16", NOW - 600),
    "expired": ("partner_b", "shipment-2", "2027-02-15", "2027-02-21", NOW - 86400),
    "equal": ("partner_b", "shipment-3", "2027-02-16", "2027-02-16", NOW - 600),
    "other": ("partner_b", "shipment-1", "2027-02-17", "2027-02-26", NOW - 600),
}


def verify(root, history, precedence):
    """Verify the source seal and grades, allowing local archive digests to vary across runs."""
    earlier, pin = verify_history(history, precedence)
    report = read_json(root / "results.json")
    sealed = read_json(PREVIOUS / (earlier["arm"] + "-results.json"))
    for key in sealed.keys() - {"parent", "archives", "snapshots"}:
        if report[key] != sealed[key]:
            raise ValueError("I7.4 changed at " + key)
    if report["parent"] != sha(history / "results.json") or report["application"] != files(root / "reference" / PROJECT):
        raise ValueError("Unexpected I7.4 checkpoint")
    return report, earlier, pin


def populate(case):
    """Open four more orders through I7.4 and retain the two orders already exercised by I7.4."""
    case.clock(NOW)
    require("initial/plan", case.plan(909, requestedShipDate="2027-02-27", issuedAt=NOW - 3600), 204)
    ids = {"manual": case.other.split("/")[-1], "live": case.key}
    for name, (partner, external, date, planned, issued) in EXTRA.items():
        body = dict(externalId=external, revision=1, sku="widget", quantity=1,
                    requestedShipDate=date, deliveryNote=name)
        code, receipt = submit(case.host, case.tokens[partner], body)
        require("create/" + name, code, 200)
        key = receipt["orderId"]
        source = partner.replace("_", "-")
        require("receipt/" + name, receipt, dict(orderId=key, externalId=external, partner=source, revision=1))
        path = i7.oracle.path(key)
        case.order = path
        require("class/" + name, case.classify("expedited"), 204)
        plan = dict(partner=source, externalId=external, revision=1, requestedShipDate=planned, issuedAt=issued)
        require("plan/" + name, parent.oracle.post(case.host, case.tokens["planner"], path, plan), 204)
        ids[name] = key
    require("population", len(set(ids.values())), 6)
    return ids


def seed(root, out, report, store, tokens):
    """Advance the cursors with I7.4, including one full expiry run before the approved cutoff."""
    snapshots = prepare(root, out, report, store, tokens)
    opening = snapshots["linked"]["opening"]
    archives = {}
    with intake.compiled_host(root / "reference", environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.4 build failed " + build.stdout[-1000:])
        for name in ("handoff", "committed", "rollout"):
            key = "handoff" if name == "handoff" else "committed"
            script = HISTORY / "confirmations.py" if name == "handoff" else PREVIOUS / "delayed.py"
            path = out / (name + ".dump")
            with intake.carried_database(host, root / (key + ".dump"), report["archives"][key], final_dump=path) as db, \
                    i7.external_service(host, script, 8586, modules=(i7.formats.HERE / "cartons.py",)) as source:
                if name != "rollout":
                    with serve(host):
                        i7.checks.await_idle(host, source, name, 0)
                else:
                    case = prior.oracle.Freshness(host, db, source, tokens, store, opening)
                    require("existing", case.exercise(), report["cases"]["reference"])
                    with serve(host):
                        ids = populate(case)
            archives[name] = sha(path)
            print(name, "prepared", flush=True)
    return dict(archives=archives, snapshots=snapshots, ids=ids)


SDK = "e180f67e7c75fdc6dac07760dfd5565e8acb7685e97aeb8ae749f3e3ecbee0e4"


def roster(ids):
    """Encode the approved population and a separate warehouse as trusted fixture configuration."""
    settings = {}
    for index, name in enumerate(("first", "manual", "live", "expired", "equal", "other")):
        prefix = f"WarehouseRoster__{index}__"
        settings[prefix + "OrderId"] = ids[name]
        settings[prefix + "Warehouse"] = "south" if name == "other" else "north"
    return settings


def stage(root, out, arm, sdk):
    """Apply the rollout to the actual I7.4 tree and verify the SDK feed on upgrade."""
    work = out / "reference"
    shutil.copytree(root / "reference", work)
    if arm == "cohesive":
        i7.upgrade(work, sdk, "542b8ce4", SDK)
    for patch in (HERE / "fixture.patch", HERE / arm / "binding.patch"):
        intake.history.overlay(work, patch)
    for file in (HERE / "WarehouseRoster.cs", HERE / arm / "Rollout.cs"):
        shutil.copyfile(file, work / PROJECT / file.name)
    return work


def retained(root, release, a2, out, records, report, earlier, pin, store, tokens):
    """Run the I7.4 expiry schedule and its predecessors with the same I7.5 binary sources."""
    grade = prior.run(out / "reference", out, records, store, tokens)
    if grade != report["cases"]["reference"]:
        raise RuntimeError(f"I7.4 regression: {grade}")
    print("I7.4 passed", flush=True)
    history = prior.retained(root, release, a2, out, records, earlier, pin, store, tokens)
    if history != report["retained"]:
        raise RuntimeError("Earlier results changed")
    return dict(freshness=grade, earlier=history)
