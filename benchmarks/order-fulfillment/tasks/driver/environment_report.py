"""Reconcile fresh control and prepared runs with the original fixed-SDK dispatches."""

import argparse
import json
from pathlib import Path

from calibration import HERE, grade_summary, measurements, submitted_result
from cohesive_evals.evidence import dump, sha
from cohesive_evals.fulfillment_history import ARMS
from transcripts import analyze

BASE = HERE / "evidence/budget-02"
ROOT = HERE / "evidence/environment-01"
STARTER = "tests/Fulfillment.Tests/"


def expected_dispatch(stage, arm, environment):
    """Permit only the pinned image and test scaffold as additions to an original dispatch."""
    dispatch = json.loads((BASE / stage / arm / "dispatch.json").read_bytes())
    if environment is None:
        return dispatch
    prepared = environment["stages"][stage][arm]
    if prepared["checks"] != dict(lockedBuild=True, placeholderExit=2, database="orders"):
        raise ValueError(f"Failed environment admission for {stage}/{arm}")
    files = prepared["tests"]
    if set(files) != {"Program.cs", "README.md", "Fulfillment.Tests.csproj", "packages.lock.json"}:
        raise ValueError("Unexpected starter files")
    for name, digest in files.items():
        if name != "packages.lock.json" and digest != sha(HERE / "environment" / name):
            raise ValueError(f"Starter differs from the admitted template at {name}")
        dispatch["source"][STARTER + name] = digest
    dispatch["authorImage"] = environment["image"]
    return dispatch


def observation(profile, stage, arm, environment):
    """Match one transcript, fixture, stop, submitted suite and independent grade without score imputation."""
    expected = expected_dispatch(stage, arm, environment)
    summary, _ = read_observation(ROOT / profile / stage / arm, profile, stage, arm, expected)
    return summary


def read_observation(folder, profile, stage, arm, expected):
    """Audit a frozen session against its expected dispatch and return its row and usage boundaries."""
    dispatch = json.loads((folder / "dispatch.json").read_bytes())
    session = json.loads((folder / "session.json").read_bytes())
    old = json.loads((BASE / stage / arm / "session.json").read_bytes())
    if dispatch != expected or session["tools"] != old["tools"]:
        raise ValueError(f"Dispatch drift at {folder}")
    measurements(folder, arm, session)
    patch = (folder / "submission.patch").read_text()
    grade = grade_summary(folder / "grade.json")
    trace = sha(folder / "events.jsonl.gz")
    record = dict(session, seconds=session["elapsedSeconds"], grade=grade, task=stage, arm=arm,
                  emptyPatch=not patch, traceSha256=trace, submittedTests=submitted_result(folder))
    summary, intervals = analyze(profile, folder, record, review=None)
    summary["loggingProjects"] = sorted({path for interval in intervals for action in interval["actions"]
                                         for path in action.get("loggingProjects", [])})
    summary["grade"] = grade
    if summary["emptyPatch"] and summary["submittedTests"] == "passed":
        raise ValueError("Unchanged starter cannot count as a passing participant suite")
    summary["instructions"] = "+++ b/SUBMISSION.md" in patch.splitlines()
    summary["testEntryChanged"] = "+++ b/" + STARTER + "Program.cs" in patch.splitlines()
    summary["offline"] = json.loads((folder / "offline.json").read_bytes())
    if stage == "ranked":
        summary["retainedCancellation"] = grade_summary(folder / "cancellation.json")
    summary["evidence"] = {p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()}
    return summary, intervals


def report():
    """Keep launch order and report each observed run separately, including interrupted attempts."""
    environment = json.loads((ROOT / "environment.json").read_bytes())
    if (environment["sdk"] != json.loads((BASE / "inputs.json").read_bytes())["sdk"]
            or environment["packages"] != sha(HERE / "environment/ubuntu-arm64.sha256")):
        raise ValueError("Environment pin drift")
    rows = []
    for stage, profiles in (("remainder", ("control", "prepared")), ("ranked", ("prepared", "control"))):
        builds = environment["stages"][stage]
        if builds["cohesive"]["tests"] != builds["cohesive-mcp"]["tests"]:
            raise ValueError("Different native test project inputs")
        for profile in profiles:
            for arm in ARMS:
                rows.append(observation(profile, stage, arm, environment if profile == "prepared" else None))
    return dict(scope="environment-pilot", environmentSha256=sha(ROOT / "environment.json"), sessions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dump(args.output, report())
