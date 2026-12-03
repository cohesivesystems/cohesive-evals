"""Grade a trusted prepared submission without changing its source workspace."""

import argparse
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from relations.runner.run import InfrastructureError, audit, manifest, validate_oracle
from .campaign import CONDITIONS, CONTROL_TASK, TASKS, copy_candidate
from .http_checks import check_http
from .qualify import DOTNET, ORACLE, ROOT, SubmissionBuildFailure, build, observe


def read_checks(workspace, oracle, output, name, prefix, count, *arguments):
    """Accept a complete boolean report only if its keys and process status agree."""
    code, checks = observe(workspace, oracle, output, name, f"--{name}", *arguments)
    ids = {f"{prefix}-{index:03}" for index in range(1, count + 1)}
    if (not isinstance(checks, dict) or set(checks) != ids
            or any(type(value) is not bool for value in checks.values())
            or code != int(not all(checks.values()))):
        raise AdapterError("protocol", f"Invalid {name} verdict report")
    return checks


def score_checks(record, workspace, oracle, output, config):
    """Grade each available checkpoint and preserve current and inherited verdicts."""
    step = record["step"]
    condition = record["condition"]
    code, original = observe(workspace, oracle, output, "equipment-optional",
                             "--condition", condition, "--submission-root", workspace)
    obligations, _, integrity = validate_oracle(original, config, condition, code)
    record["treatmentIntegrity"] = integrity
    checks = record["checks"]
    checks[TASKS[0]] = {obligation["id"]: obligation["status"] == "passed" for obligation in obligations}
    if step >= 2:
        checks[TASKS[1]] = read_checks(workspace, oracle, output, "equipment-type", "LSM-TYPE", 5)
    if step >= 3:
        checks[TASKS[2]] = read_checks(workspace, oracle, output, "stops", "LSM-STOPS", 5)
    if step >= 4:
        region_data = output / "region-data"
        region_data.mkdir()
        checks[TASKS[3]] = read_checks(
            workspace, oracle, output, "database-region", "LSM-REGION", 5, region_data, "reference")
    if step >= 5:
        control = record["task"] == CONTROL_TASK
        checks[TASKS[4]] = check_http(DOTNET, workspace, oracle, output, "control" if control else "reference")
        if control:
            # The control supersedes the original page-size response. Other
            # HTTP checks remain attached to the earlier checkpoint.
            checks[CONTROL_TASK] = {"LSM-HTTP-004": checks[TASKS[4]].pop("LSM-HTTP-004")}
    if step >= 6:
        edit_data = output / "edit-data"
        edit_data.mkdir()
        checks[TASKS[5]] = read_checks(
            workspace, oracle, output, "dispatch-note", "LSM-WRITE", 5, edit_data, "reference")


def grade(prepared, output):
    """Copy and score a prepared submission. Preserve diagnostic categories and raw logs."""
    prepared = prepared.resolve()
    output = output.resolve()
    if output.is_relative_to(ROOT) or output.is_relative_to(prepared):
        raise ValueError("choose an evidence directory outside the source and prepared workspace")
    metadata_path = prepared / "prepared.json"
    metadata = json.loads(metadata_path.read_text())
    step, condition = metadata["step"], metadata["condition"]
    if step not in range(1, 7) or condition not in CONDITIONS:
        raise ValueError("invalid prepared checkpoint identity")
    control = metadata["mode"] == "control"
    task = CONTROL_TASK if control else TASKS[step - 1]
    if metadata["task"] != task or (control and step != 5):
        raise ValueError("invalid prepared checkpoint identity")
    if sha(prepared / "task.md") != metadata["taskSha256"]:
        raise ValueError("prepared task prompt changed")

    output.mkdir()
    record = {
        "condition": condition, "step": step, "task": task, "mode": metadata["mode"],
        "preparedManifestSha256": sha(metadata_path), "validity": "valid", "outcome": "incomplete",
        "contractBuild": "notEvaluated", "visibleTests": "notEvaluated",
        "treatmentIntegrity": "notEvaluated", "checks": {},
    }
    try:
        workspace = output / "submission"
        copy_candidate(prepared / "workspace", workspace)
        dump(output / "submission.json", manifest(workspace))
        config = json.loads((ROOT / "relations/runner/config.v0.1.json").read_text())
        if not audit(workspace, config, condition, False, output / "workspace-audit.log"):
            raise AdapterError("configuration", "Submission failed the workspace audit")
        oracle = output / "oracle"
        shutil.copytree(ORACLE / "src/LoadSearch.Oracle", oracle, ignore=shutil.ignore_patterns("bin", "obj"))
        record["visibleTests"] = build(workspace, oracle, output, step, require_visible=False)
        record["contractBuild"] = "passed"
        dll = oracle / "bin/Debug/net10.0/LoadSearch.Oracle.dll"
        score_checks(record, workspace, dll, output, config)
        record["stepVerdicts"] = {task: "passed" if all(checks.values()) else "failed"
                                  for task, checks in record["checks"].items()}
        if (record["visibleTests"] == "passed" and record["treatmentIntegrity"] == "passed"
                and all(verdict == "passed" for verdict in record["stepVerdicts"].values())):
            record["outcome"] = "complete"
    except SubmissionBuildFailure as error:
        record.update(contractBuild="failed", visibleTests=error.visible_tests, reason=str(error))
    except (AdapterError, InfrastructureError, OSError, ValueError, KeyError, TypeError, ET.ParseError) as error:
        record.update(validity="invalid", outcome="notScored", reason=str(error))
    dump(output / "grade.json", record)
    return 2 if record["validity"] == "invalid" else 0


def main():
    """Read one prepared checkpoint and retain a separate grading directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(grade(args.prepared, args.output))


if __name__ == "__main__":
    main()
