"""Stage the I7.3 order histories and feed cursors for the freshness evolution."""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent / "partner-explanations"
sys.path.insert(0, str(HISTORY))
import qualify_history as previous
from prepare_history import prepare, verify as verify_precedence, PROJECT, i7, intake, parent, serve
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import files
from intake_checks import require


def verify(root, precedence):
    """Bind this replay to I7.3 and the specific I7.2 checkpoint from which it started."""
    pin = verify_precedence(precedence)
    report = read_json(root / "results.json")
    expected = read_json(HISTORY / (pin["arm"] + "-results.json"))
    for key in expected.keys() - {"snapshots", "parent", "opening"}:
        if report[key] != expected[key]:
            raise ValueError("I7.3 parent changed at " + key)
    if report["parent"] != sha(precedence / "results.json") or report["opening"] != pin["offlineSnapshot"]:
        raise ValueError("Wrong I7.2 parent")
    if files(root / "reference" / PROJECT) != report["application"]:
        raise ValueError("I7.3 application changed")
    return report, pin


def seed(root, precedence, out, report, store, tokens):
    """Migrate all cursors once on I7.3 and carry the full ten-decision sequence into a new dump."""
    snapshots = prepare(root, out, report, store, tokens)
    opening = snapshots["linked"]["opening"]
    saved = {}
    with intake.compiled_host(root / "reference", environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.3 build failed " + build.stdout[-1000:])
        for name in ("handoff", "committed"):
            target = out / (name + ".dump")
            with intake.carried_database(host, precedence / "offline.dump", report["opening"], final_dump=target) as db, \
                    i7.external_service(host, HISTORY / "confirmations.py", 8586,
                                        modules=(i7.formats.HERE / "cartons.py",)) as source:
                history = previous.oracle.History(host, db, source, tokens, store, opening)
                if name == "handoff":
                    with serve(host):
                        i7.checks.await_idle(host, source, name, 0)
                        history.check("handoff", 0)
                else:
                    grade = history.exercise_history(True)
                    require("history", grade, report["cases"]["reference"])
            saved[name] = sha(target)
    return dict(snapshots=snapshots, archives=saved)



SDK = "1f32589a9ed7a7710b6e6d961f665f4059325228ec992b665f09d130c5c814fb"


def stage(root, out, arm, sdk):
    """Copy the sealed I7.3 application and apply the shared clock and condition-specific edits."""
    work = out / "reference"
    shutil.copytree(root / "reference", work)
    if arm == "cohesive":
        i7.upgrade(work, sdk, "2979deb7", SDK)
    shutil.copyfile(HERE / "FixtureClock.cs", work / PROJECT / "FixtureClock.cs")
    for patch in (HERE / "fixture.patch", HERE / arm / "binding.patch"):
        intake.history.overlay(work, patch)
    return work


def retained(root, release, a2, out, records, history, precedence, store, tokens):
    """Regrade every earlier positive schedule from the matching parent after cursor handoff."""
    work = out / "reference"
    handoff = records["archives"]["handoff"]
    snapshots = records["snapshots"]
    for name, item in snapshots.items():
        if sha(out / (name + ".dump")) != item["sha256"]:
            raise ValueError("Snapshot changed for " + name)
    # The I7.3 grader names its opening offline.dump. Reuse its full schedule on the migrated cursor.
    shutil.copyfile(out / "handoff.dump", out / "offline.dump")
    grade = previous.run(work, out, {"offlineSnapshot": handoff}, store, tokens, snapshots["linked"]["opening"], True)
    if grade != history["cases"]["reference"]:
        raise RuntimeError(f"I7.3 regression: {grade}")
    print("I7.3 passed", flush=True)
    earlier = previous.retained(root, release, a2, out, snapshots, precedence, store, tokens)
    if earlier != history["retained"]:
        raise RuntimeError("Earlier results changed")
    return dict(history=grade, earlier=earlier)
