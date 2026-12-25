"""Publish usage counters and frozen changes separately from private controller logs."""
import argparse
import gzip
from hashlib import sha256
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.budget import CALIBRATION, COUNTERS, Meter, token_updates
from author import ARMS, COMMON, CS, IMAGE, LEAN, REQUEST
from sources import TASK


def lines(patch):
    """Count net nonblank lines in the known production, upgrade and test files."""
    counts = dict(application=0, migration=0, tests=0)
    group = None
    for line in patch.decode().splitlines():
        if line.startswith("--- "):
            group = None
        elif line.startswith("+++ b/"):
            path = line[6:]
            if path.endswith((".cs", ".lean")):
                group = "application"
            elif path == "migrate.sh":
                group = "migration"
            elif path == "test.sh" or path.startswith(("tests/", "test_")):
                group = "tests"
            elif path not in {".gitignore", "SUBMISSION.md"}:
                raise ValueError(f"Unclassified pilot file {path}")
        elif group and line.startswith(("+", "-")) and line[1:].strip():
            counts[group] += 1 if line[0] == "+" else -1
    return counts


def audit(arm, record, patch):
    """Recompute the observed stop, check the exact success ledger and bind it to source."""
    dispatch, session, grade = (record[key] for key in ("dispatch", "session", "grade"))
    packet = CALIBRATION.prompt(REQUEST.read_text()) + COMMON + (LEAN if arm == "lean-rust" else CS)
    if (dispatch["arm"], dispatch["packet"], dispatch["policy"], dispatch["tokens"], dispatch["image"]) != (
            arm, packet, CALIBRATION.name, CALIBRATION.limit, IMAGE):
        raise ValueError("Dispatch drift")
    meter = Meter(CALIBRATION)
    for update in record["updates"]:
        meter.update(update)
    if meter.summary() != session["budget"] or meter.usage != {k: session["usage"][k] for k in COUNTERS}:
        raise ValueError("Inconsistent session usage")
    if (meter.crossing is not None) != (session["stop"] == "token-budget"):
        raise ValueError("Inconsistent budget stop")
    if sha256(patch).hexdigest() != grade["patch"]:
        raise ValueError("Changed submission")
    expected = read_json(TASK / "evidence/cohesive/repaired-grade.json")["scenarios"]
    if grade["kind"] == "passed" and grade["scenarios"] != expected:
        raise ValueError("Incomplete success ledger")
    return dict(stop=session["stop"], seconds=session["elapsedSeconds"], charged=meter.charged,
                gross=meter.usage["totalTokens"], cached=meter.usage["cachedInputTokens"],
                output=meter.usage["outputTokens"], netLines=lines(patch),
                independent=grade["kind"], tests=grade["tests"],
                checks=sum(len(s["checks"]) for s in grade["scenarios"]))


def publish(root, output, arm):
    """Retain only numerical usage updates, the dispatch, final counters, patch and grade."""
    source = root / "pilot" / arm / "frozen"
    folder = output / arm
    folder.mkdir(parents=True)
    patch = (source / "submission.patch").read_bytes()
    events = source / "events.jsonl.gz"
    updates = [{k: total[k] for k in COUNTERS} for total, _ in token_updates(events)]
    record = dict(dispatch=read_json(source / "dispatch.json"), session=read_json(source / "session.json"),
                  updates=updates, traceSha256=sha(events), grade=read_json(root / f"grade-{arm}/grade.json"))
    result = audit(arm, record, patch)
    dump(folder / "record.json", record)
    (folder / "submission.patch.gz").write_bytes(gzip.compress(patch, mtime=0))
    return result


def unpack(folder, destination):
    """Verify an archived submission and prepare its two replay inputs without running it."""
    record = read_json(folder / "record.json")
    patch = gzip.decompress((folder / "submission.patch.gz").read_bytes())
    audit(folder.name, record, patch)
    destination.mkdir(parents=True)
    dump(destination / "dispatch.json", record["dispatch"])
    (destination / "submission.patch").write_bytes(patch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--unpack", action="store_true")
    args = parser.parse_args()
    if args.unpack:
        unpack(args.source, args.output)
    else:
        dump(args.output / "summary.json", {arm: publish(args.source, args.output, arm) for arm in ARMS})
