"""Verify the I7.2 application, carry its active orders forward and re-enroll the retained fixtures."""

from copy import deepcopy
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "partner-precedence"
sys.path.insert(0, str(PREVIOUS))
import qualify_precedence as parent
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve
from intake_checks import require

i7 = parent.i7
intake = parent.intake
release = parent.prior
PROJECT = parent.PROJECT
SDK = "625742c802a8a34cc6139a2fe9b00ce96a1090418815ef5d9ef193e0701aaf87"


def comparable_cases(cases):
    """Ignore only a run-specific opaque ID after checking equality across both controls and replies."""
    result = deepcopy(cases)
    promise = result["manual"]["expected"][2]
    if not isinstance(promise, str) or not promise:
        raise ValueError("Missing promise identity in I7.2 evidence")
    for name in ("manual", "note"):
        for side in ("expected", "observed"):
            reply = result[name][side]
            if reply[2] != promise:
                raise ValueError("Inconsistent promise identity in I7.2 evidence")
            reply[2] = "<same-promise>"
    return result


def verify(root):
    """Reject any changed application, grades or input archive. Snapshot digests are local to each run."""
    report = read_json(root / "results.json")
    arm = report["arm"]
    if arm not in ("conventional", "cohesive"):
        raise ValueError("Unknown reference")
    pin = read_json(PREVIOUS / f"{arm}-results.json")
    if comparable_cases(report["cases"]) != comparable_cases(pin["cases"]):
        raise ValueError("I7.2 case grades changed")
    for field in pin.keys() - {"snapshots", "offlineSnapshot", "parent", "cases"}:
        if report[field] != pin[field]:
            raise ValueError("I7.2 report differs on " + field)
    if files(root / "reference" / PROJECT) != report["application"]:
        raise ValueError("Changed I7.2 sources")
    if sha(root / "offline.dump") != report["offlineSnapshot"]:
        raise ValueError("Changed I7.2 order archive")
    return report


def stage(root, out, arm, sdk):
    """Relock only the Cohesive copy and apply one fixture and one condition-specific overlay."""
    work = out / "reference"
    shutil.copytree(root / "reference", work)
    if arm == "cohesive":
        i7.upgrade(work, sdk, "7e54b993", SDK)
    for patch in (HERE / "fixture.patch", HERE / arm / "binding.patch"):
        intake.history.overlay(work, patch)
    for source in (HERE / arm).glob("*.cs"):
        shutil.copyfile(source, work / PROJECT / source.name)
    return work


def prepare(root, out, report, store, tokens):
    """Upgrade older cursors with the unmodified I7.2 host before testing their next migration."""
    snapshots = {}
    with intake.compiled_host(root / "reference", environment=tokens | i7.ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.2 build failed " + build.stdout[-900:])
        for case, digest in report["snapshots"].items():
            script = (PREVIOUS / "changes.py" if case == "linked" else
                      i7.HERE / "amendments.py" if case == "idle" else release.HERE / "proposals.py")
            path = out / (case + ".dump")
            with intake.carried_database(host, root / path.name, digest, final_dump=path) as db, \
                    i7.live(host) as first, i7.external_service(host, script, 8586,
                        modules=(i7.formats.HERE / "cartons.py",)) as source, serve(host):
                i7.formats.backfill.checks.await_event(host, first, "live", ["live", 1, "idle"], 2)
                i7.checks.await_idle(host, source, "upgrade", 0)
                opening = i7.oracle.capture(host, db, intake.LAYOUTS[store], tokens)
                if case == "linked":
                    target = i7.oracle.path(opening["actors"]["partner-b"])
                    opening["identity"] = release.oracle.delivery(host, tokens["ACTIVITY_A"], target)[2]
                    require("promise", bool(opening["identity"]), True)
            snapshots[case] = dict(sha256=sha(path), opening=opening)
    return snapshots


def retained(root, i71, a2, out, snapshots, report, store, tokens):
    """Require both I7.2 live orders, the cold restore and every earlier positive grade unchanged."""
    work = out / "reference"
    target = out / "raced.dump"
    linked = snapshots["linked"]
    grades = {}
    for label in ("planning-first", "partner-first"):
        first = label == "planning-first"
        grades[label] = parent.run(work, out, linked, store, tokens, first, first, target if first else None)
        print(label, grades[label], flush=True)
        if grades[label] != report["cases"][label]:
            raise RuntimeError(f"Failed I7.2 {label}: {grades[label]}")
    grades["offline"] = parent.offline(work, target, store, tokens, linked["opening"])
    if grades["offline"] != report["cases"]["offline"]:
        raise RuntimeError(f"Failed offline release: {grades['offline']}")
    # The earlier runner uses the preceding application for fresh source handoffs
    # and the original pre-I7.1 archive for its direct cold-upgrade test.
    pin = parent.verify(i71)
    if pin["arm"] != report["arm"] or sha(i71 / "results.json") != report["parent"]:
        raise ValueError("Wrong release checkpoint")
    base = out / "retained-parent"
    base.mkdir()
    shutil.copytree(root / "reference", base / "reference")
    shutil.copyfile(i71 / "known.dump", base / "known.dump")
    earlier = parent.retained(base, a2, out, snapshots, pin, tokens, store)
    if earlier != report["retained"]:
        raise RuntimeError("Earlier results changed")
    return dict(precedence=grades, earlier=earlier)
