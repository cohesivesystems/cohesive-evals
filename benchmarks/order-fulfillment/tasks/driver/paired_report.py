"""Verify a complete pair of fixed implementations without assigning authoring scores."""
import argparse
import json
from pathlib import Path

import concurrency_audit
import matched_report
import native_history
from paired_durability import ARCHIVE, FROZEN, REPORTS, SPEC, oracle
from cohesive_evals.evidence import read_json, sha


def verify_source(arm, source):
    """Reject crossed arms, unqualified deployments or different conventional submissions."""
    pin = SPEC["arms"][arm]
    if arm == "conventional":
        if source != {key: pin[key] for key in ("inputs", "sdk", "scheduler")}:
            raise ValueError("Unexpected .NET control")
        if {name: sha(ARCHIVE / name) for name in FROZEN} != FROZEN:
            raise ValueError("Archived .NET submission changed")
    else:
        build = source["build"]
        if (any(source[k] != pin[k] for k in ("fixture", "emulator"))
                or any(build[k] != pin[k] for k in ("runtime", "sourceArchive"))
                or not pin["hashes"].items() <= build["hashes"].items()):
            raise ValueError("Unexpected Lean/Rust build")


def inventory(report):
    """Reconcile the two supply levels independently of which six senders won."""
    cases = report["cases"]
    if [case["initial"] for case in cases] != [12, 5]:
        raise ValueError("Incomplete inventory schedule")
    winners = []
    for case in cases:
        if case["kind"] == "behavior":
            winners.append(None)
            continue
        if case["kind"] != "passed" or case["ledger"] != case["afterReplay"]:
            raise ValueError("Unverified inventory")
        replies = {key: tuple(value) for key, value in case["results"].items()}
        observed = concurrency_audit.verify(case["initial"], replies, case["ledger"])
        if observed != case["winners"]:
            raise ValueError("Unmatched winning orders")
        winners.append(len(observed))
    if report["kind"] != ("passed" if None not in winners else "behavior"):
        raise ValueError("Inconsistent inventory grade")
    return winners


def measured_oracle():
    """Recover the three inputs changed since the paired run, keeping other provenance checks live."""
    expected = oracle()
    archive = Path(__file__).resolve().parents[2] / "durability/lean-rust-paired/verifier"
    for name in ("tasks/driver/native_history.py", "tasks/driver/author_database.py", "durability/verify.py"):
        expected[name] = sha(archive / (Path(name).name + ".txt"))
    return expected


def score(folder, arm, *, archived=False):
    """Check provenance, then apply the matched recovery and native-history rules."""
    run = read_json(folder / "run.json")
    expected = measured_oracle() if archived else oracle()
    if (run["arm"] != arm or run["oracle"] != expected or run["postgres"] != SPEC["postgres"]
            or run["results"] != {name: sha(folder / name) for name in REPORTS}):
        raise ValueError("Stale paired evidence")
    verify_source(arm, run["source"])
    grade = matched_report.recovery_score(read_json(folder / "grade.json"))
    if grade["kind"] not in ("passed", "behavior"):
        raise ValueError("No complete recovery grade")
    native = read_json(folder / "native.json")
    if native.get("protocol") != "committed-effects-v2":
        raise ValueError("Missing committed effects audit")
    for case in native["cases"].values():
        if "runs" in case and (case["baseline"] or native_history.classify(case["runs"]) != case["kind"]):
            raise ValueError("Invalid workflow history")
        if case["kind"] == "separate-activities" and not case.get("runs"):
            raise ValueError("Absent activities")
    verdict = native_history.compliance(native)
    if verdict != native["compliance"] or verdict == "unverified":
        raise ValueError("Incomplete native grade")
    winners = inventory(read_json(folder / "concurrency.json"))
    return dict(recovery=grade, native=verdict, winners=winners,
                passed=grade["kind"] == verdict == "passed" and None not in winners)


def compare(root, *, archived=False):
    """Require both named arms from the registered experiment, including any behavioral misses."""
    return {arm: score(root / arm, arm, archived=archived) for arm in SPEC["arms"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--archived", action="store_true", help="Verify the retained #349 pair with its measured inputs")
    args = parser.parse_args()
    print(json.dumps(compare(args.folder, archived=args.archived), indent=2))
