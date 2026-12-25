"""Carry real I7.5 timelines, checked order identities and resumable partner cursors into I7.6."""

from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "partner-rollout"
sys.path.insert(0, str(PREVIOUS))
import qualify_rollout as prior
from prepare_rollout import (EXTRA, HISTORY, NOW, PREVIOUS as FRESHNESS, PROJECT, i7, intake,
                             parent, prepare, roster, serve, verify as verify_freshness)
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import files
from intake_checks import request, require

SDK = "c16b3fa41e2a0336e980b39b4d1043177b3b588acb2bf90752840bb1f2163ab6"


def verify(root, freshness, history, precedence):
    """Reject different parent applications or grades, allowing fresh PostgreSQL archive hashes."""
    earlier = verify_freshness(freshness, history, precedence)
    report = read_json(root / "results.json")
    sealed = read_json(PREVIOUS / (earlier[0]["arm"] + "-results.json"))
    for key in sealed.keys() - {"parent", "archives", "snapshots"}:
        if report[key] != sealed[key]:
            raise ValueError("I7.5 changed at " + key)
    if report["parent"] != sha(freshness / "results.json") or report["application"] != files(root / "reference" / PROJECT):
        raise ValueError("Unexpected rollout checkpoint")
    return report, earlier


def population(root, report, store, tokens):
    """Recover the fixed roster from public origins, never the proposals or policy being graded."""
    keys = {("partner-a", "ext-17"): "manual", ("partner-b", "ext-17"): "live"}
    for name, (source, number, *_) in EXTRA.items():
        keys[source.replace("_", "-"), number] = name
    ids = {}
    with intake.compiled_host(root / "reference", environment=tokens) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.5 build failed " + build.stdout[-1000:])
        with intake.carried_database(host, root / "rollout.dump", report["archives"]["rollout"]) as db, serve(host):
            for key in i7.checks.prior.order_keys(db, intake.LAYOUTS[store]):
                status, body = request(host, tokens["ACTIVITY_A"], i7.oracle.path(key) + "/origin")
                if status == 200:
                    label = keys.get((body["partner"], body["externalId"]))
                    if label is not None:
                        if label in ids:
                            raise ValueError("Duplicate roster origin")
                        ids[label] = key
    if set(ids) != set(keys.values()) or len(set(ids.values())) != 6:
        raise ValueError("Missing or ambiguous order identity")
    return ids


def seed(root, out, report, store, tokens):
    """Use the predecessor to advance old cursors and complete the interrupted North rollout."""
    ids = population(root, report, store, tokens)
    snapshots = prepare(root, out, report, store, tokens)
    archives = {}
    scripts = {"handoff": HISTORY / "confirmations.py", "committed": FRESHNESS / "delayed.py",
               "rollout": PREVIOUS / "amendment.py", "approved": PREVIOUS / "amendment.py"}
    with intake.compiled_host(root / "reference", environment=tokens | i7.formats.SECOND | roster(ids)) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.5 build failed " + build.stdout[-1000:])
        for name, script in scripts.items():
            key = "rollout" if name == "approved" else name
            path = out / (name + ".dump")
            with intake.carried_database(host, root / (key + ".dump"), report["archives"][key], final_dump=path) as db, \
                    i7.external_service(host, script, 8586, modules=(i7.formats.HERE / "cartons.py",)) as source:
                if name == "approved":
                    case = prior.oracle.Rollout(host, db, source, tokens, store, snapshots["linked"]["opening"])
                    require("approved", case.exercise(ids), report["cases"]["reference"])
                else:
                    with serve(host):
                        i7.checks.await_idle(host, source, name, 0)
            archives[name] = sha(path)
            print(name, "prepared", flush=True)
    return dict(archives=archives, snapshots=snapshots, ids=ids)


def stage(root, out, arm, sdk):
    """Apply the condition-specific delta on an isolated copy, verifying the new packages and lock."""
    work = out / "reference"
    shutil.copytree(root / "reference", work)
    if arm == "cohesive":
        i7.upgrade(work, sdk, "f3817269", SDK)
    for patch in (HERE / "fixture.patch", HERE / arm / "binding.patch"):
        intake.history.overlay(work, patch)
    for source in (HERE / "PreviewRoute.cs", HERE / arm / "Preview.cs"):
        shutil.copyfile(source, work / PROJECT / source.name)
    return work


def retained(root, release, a2, out, records, report, earlier, store, tokens):
    """Require live I7.5 rollout and inherited schedules to reproduce their sealed positive results."""
    grade = prior.run(out / "reference", out, records, store, tokens)
    if grade != report["cases"]["reference"]:
        raise RuntimeError(f"I7.5 regression: {grade}")
    print("I7.5 passed", flush=True)
    history = prior.retained(root, release, a2, out, records, *earlier, store, tokens)
    if history != report["retained"]:
        raise RuntimeError("Earlier results changed")
    return dict(rollout=grade, earlier=history)
