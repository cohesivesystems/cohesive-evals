"""Predeclare paired Relations campaigns and run only an admitted model configuration."""

import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from random import Random
import re

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture
from .campaign import CONDITIONS, CONTROL_TASK, prepare
from .container_grade import score
from .qualify import BASELINE, ROOT
from .responses_driver import OpenAITransport, Profile, execute
from .sandbox import SDK_IMAGE


PHASES = ("calibration", "pilot", "independent", "carried-forward")
AUDIT = ROOT / "relations/cases/load-search-mapping/baseline-audit.md"
AUDIT_ITEMS = (
    "Reviewer name and relevant C# experience recorded.",
    "Relationship to Cohesive and conflicts of interest recorded.",
    "Conventional implementation judged idiomatic without reference to the Cohesive implementation.",
    "Visible guidance and task distance compared across conditions.",
    "Requested changes, disposition, and final sign-off recorded.",
)


def now():
    """Use UTC timestamps for the protocol's batch start window."""
    return datetime.now(timezone.utc)


def review_complete(text):
    """Check only the independent review section, excluding the provisional review."""
    match = re.search(r"^### Independent review gate\n(.+?)(?=^#{1,3} |\Z)", text, re.M | re.S)
    if match is None:
        return False
    checked = re.findall(r"^- \[[xX]\] ([^\n]+(?:\n[ \t]+[^\n]+)*)", match[1], re.M)
    return set(AUDIT_ITEMS) <= {" ".join(item.split()) for item in checked}


def source_revision():
    """Pin committed evaluation files and reject proposed runs with local drift."""
    changed = capture("git", "status", "--porcelain", "--untracked-files=all", "--", "relations", "cohesive_evals", cwd=ROOT)
    if changed:
        raise ValueError("commit evaluation source changes before planning or running a campaign")
    return capture("git", "rev-parse", "HEAD", cwd=ROOT)


def schedule(phase, seed, repetitions):
    """Predeclare alternating condition order in pairs and preserve step order within each chain."""
    if phase not in PHASES or type(seed) is not int or type(repetitions) is not int or repetitions < 1:
        raise ValueError("invalid campaign phase, seed or repetitions")
    fixed = {"calibration": 2, "pilot": 5}
    if phase in fixed and repetitions != fixed[phase]:
        raise ValueError(f"protocol v0.1 requires {fixed[phase]} pairs for {phase}")
    steps = [(1, False)] if phase in fixed else [(step, False) for step in range(1, 7)]
    if phase == "independent":
        steps += [(5, True)]
    rng = Random(seed)
    slots = []
    for pair in range(1, repetitions + 1):
        for step, control in steps:
            order = list(CONDITIONS)
            rng.shuffle(order)
            for condition in order:
                task = CONTROL_TASK if control else str(step)
                slots.append({"id": f"{pair:02}-{task}-{condition}", "pair": pair, "step": step,
                              "condition": condition, "control": control})
    return slots


def make_plan(phase, seed, repetitions, profile, image, invalid_retries):
    """Bind the model, exact source, image and schedule before any request is made."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("pin the scoring image by its immutable ID")
    if type(invalid_retries) is not int or invalid_retries < 0:
        raise ValueError("invalid retries must be nonnegative")
    return {
        "schema": "relations-sequence-plan/v1", "phase": phase, "seed": seed, "repetitions": repetitions,
        "invalidRetries": invalid_retries,
        "artifacts": {"revision": source_revision(), "baseline": BASELINE,
                      "sdkImage": SDK_IMAGE, "scoringImage": image, "profile": asdict(profile)},
        "slots": schedule(phase, seed, repetitions),
    }


def calibration_outcome(trials):
    """Apply the v0.1 ceiling/floor test to exactly four valid calibration trials."""
    for condition in CONDITIONS:
        results = [trial["outcome"] for trial in trials if trial["condition"] == condition]
        if len(results) != 2 or any(value not in {"complete", "incomplete"} for value in results):
            return "invalid"
    if len(trials) != 4:
        return "invalid"
    outcomes = {trial["outcome"] for trial in trials}
    if outcomes == {"complete"}:
        return "ceiling"
    if outcomes == {"incomplete"}:
        return "floor"
    return "mixed"


def require_calibrated(record_path, plan):
    """Verify the completed, mixed v0.1 calibration bundle against its raw evidence."""
    calibration = json.loads(record_path.read_text())
    if (calibration["phase"] != "calibration" or calibration["mode"] != "live"
            or calibration.get("status") != "complete" or not calibration.get("endedAt")
            or calibration["artifacts"] != plan["artifacts"]
            or calibration_outcome(calibration["trials"]) != "mixed"):
        raise ValueError("pilot requires valid mixed calibration on the same frozen artifacts")
    folder = record_path.parent
    calibrated_plan = json.loads((folder / "plan.json").read_text())
    trials = calibration["trials"]
    planned_slots = schedule("calibration", calibrated_plan["seed"], 2)
    if (calibrated_plan["phase"] != "calibration" or calibrated_plan["artifacts"] != plan["artifacts"]
            or calibrated_plan["slots"] != planned_slots or sha(folder / "plan.json") != calibration["planSha256"]):
        raise ValueError("calibration plan differs from the recorded trial order or artifacts")
    for slot, trial in zip(planned_slots, trials, strict=True):
        if {key: trial[key] for key in slot} != slot:
            raise ValueError("calibration trial order differs from the plan")
        attempts = trial["attempts"]
        attempt = attempts[-1]
        evidence = folder / f"{slot['id']}-attempt-{len(attempts):02}"
        agent_path = evidence / "submission/agent.json"
        grade_path = evidence / "scoring/reports/grade/grade.json"
        if (sha(agent_path) != attempt["agentSha256"] or sha(grade_path) != attempt["gradeSha256"]):
            raise ValueError("calibration trial evidence differs from its receipt")
        agent = json.loads(agent_path.read_text())
        grade = json.loads(grade_path.read_text())
        if (agent["mode"] != "live" or agent["status"] != "valid" or agent["profile"] != plan["artifacts"]["profile"]
                or agent["workspace"]["condition"] != slot["condition"] or agent["workspace"]["step"] != 1
                or grade["condition"] != slot["condition"] or grade["step"] != 1 or grade["validity"] != "valid"
                or grade["outcome"] != trial["outcome"] or attempt["outcome"] != trial["outcome"]):
            raise ValueError("calibration receipt disagrees with its agent or grade")


def admit(plan_path, approval, calibration_path):
    """Validate review evidence and the approved plan digest before reading any API credentials."""
    raw = plan_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != approval:
        raise ValueError("reviewed campaign plan checksum differs")
    plan = json.loads(raw)
    artifacts = plan["artifacts"]
    if not review_complete(AUDIT.read_text()):
        raise ValueError("record independent baseline sign-off before launching a live campaign")
    current = make_plan(plan["phase"], plan["seed"], plan["repetitions"], Profile(**artifacts["profile"]),
                        artifacts["scoringImage"], plan["invalidRetries"])
    if plan != current:
        raise ValueError("the approved plan, source revision or pinned artifacts changed")
    if plan["phase"] == "pilot":
        if calibration_path is None:
            raise ValueError("pilot requires a calibration record")
        require_calibrated(calibration_path, plan)
    return plan, raw


def verify_images(plan):
    """Check that the pinned tool and grading images exist before a model request is possible."""
    artifacts = plan["artifacts"]
    for reference in (artifacts["scoringImage"], artifacts["sdkImage"]):
        image_id = capture("docker", "image", "inspect", "--format", "{{.Id}}", reference)
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            raise ValueError(f"could not verify local image {reference}")
        if reference == artifacts["scoringImage"] and image_id != reference:
            raise ValueError("grading image does not match the approved ID")


def one_attempt(plan, slot, path, parent, transport, deadline):
    """Prepare, run, and privately grade one attempt, retaining all three artifact paths."""
    prepared = path / "prepared"
    submission = path / "submission"
    scoring = path / "scoring"
    artifacts = plan["artifacts"]
    if source_revision() != artifacts["revision"]:
        raise ValueError("reviewed evaluation source changed before launch")
    prepare(prepared, slot["condition"], slot["step"], parent, control=slot["control"])
    if parent is not None:
        prior_source = json.loads((parent / "agent.json").read_text())["sourceAfter"]
        if json.loads((prepared / "prepared.json").read_text())["previousSubmission"] != prior_source:
            raise ValueError("carried submission differs from its audited predecessor")
    execute(prepared, submission, Profile(**artifacts["profile"]), transport, replay=False, start_before=deadline)
    agent = json.loads((submission / "agent.json").read_text())
    result = {"outcome": "invalid", "reason": agent.get("detail", agent["termination"]),
              "startedAt": agent["startedAt"], "submission": str(submission),
              "agentSha256": sha(submission / "agent.json")}
    if agent["status"] == "valid":
        if source_revision() != artifacts["revision"]:
            raise ValueError("reviewed evaluation source changed before grading")
        score(submission, scoring, artifacts["scoringImage"])
        grade_path = scoring / "reports/grade/grade.json"
        grade = json.loads(grade_path.read_text())
        result["gradeSha256"] = sha(grade_path)
        if grade["validity"] == "valid":
            result.update(outcome=grade["outcome"], reason=grade.get("reason"),
                          stepVerdicts=grade.get("stepVerdicts", {}))
        else:
            result["reason"] = grade.get("reason", "invalid grade")
    return result


def run_campaign(plan, raw, approval, output, transport):
    """Follow the fixed schedule, keeping invalids and never substituting references into a chain."""
    if output.is_relative_to(ROOT):
        raise ValueError("choose an evidence directory outside the source checkout")
    output.mkdir()
    started = now()
    phase = plan["phase"]
    deadline = started + timedelta(hours=24) if phase == "pilot" else None
    trials = []
    parents = {}
    report = {"phase": phase, "mode": "live", "planSha256": approval, "artifacts": plan["artifacts"],
              "startedAt": started.isoformat(), "deadline": deadline.isoformat() if deadline else None,
              "trials": trials}
    (output / "plan.json").write_bytes(raw)
    for slot in plan["slots"]:
        chain = (slot["pair"], slot["condition"])
        parent = parents.get(chain)
        carry = phase == "carried-forward" and slot["step"] > 1
        trial = {**slot, "attempts": [], "outcome": "invalid"}
        if carry and parent is None:
            trial.update(outcome="prerequisiteUnavailable", reason="no valid preceding submission")
        else:
            for index in range(1, plan["invalidRetries"] + 2):
                if deadline is not None and now() >= deadline:
                    trial["reason"] = "batch start window expired"
                    break
                path = output / f"{slot['id']}-attempt-{index:02}"
                path.mkdir()
                try:
                    result = one_attempt(plan, slot, path, parent if carry else None, transport, deadline)
                except (AdapterError, ValueError, OSError, KeyError) as error:
                    result = {"outcome": "invalid", "reason": str(error)}
                trial["attempts"].append(result)
                trial["outcome"] = result["outcome"]
                if result["outcome"] in {"complete", "incomplete"}:
                    if phase == "carried-forward":
                        parents[chain] = Path(result["submission"])
                    break
            if trial["outcome"] == "invalid":
                parents.pop(chain, None)
        trials.append(trial)
        dump(output / "batch.json", report)
    report["endedAt"] = now().isoformat()
    report["status"] = "complete" if all(trial["outcome"] in {"complete", "incomplete"} for trial in trials) else "incomplete"
    if phase == "calibration":
        report["calibrationOutcome"] = calibration_outcome(trials)
    dump(output / "batch.json", report)
    return 0 if report["status"] == "complete" else 2


def main():
    """Write an offline review plan or start its already approved live campaign."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    planning = commands.add_parser("plan")
    planning.add_argument("output", type=Path)
    planning.add_argument("--phase", choices=PHASES, required=True)
    planning.add_argument("--seed", type=int, required=True)
    planning.add_argument("--pairs", type=int, required=True)
    planning.add_argument("--invalid-retries", type=int, default=0)
    planning.add_argument("--profile", type=Path, required=True)
    planning.add_argument("--image", required=True)
    live = commands.add_parser("run")
    live.add_argument("plan", type=Path)
    live.add_argument("output", type=Path)
    live.add_argument("--approved-sha256", required=True)
    live.add_argument("--calibration", type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        plan = make_plan(args.phase, args.seed, args.pairs, Profile(**json.loads(args.profile.read_text())),
                         args.image, args.invalid_retries)
        plan_path = args.output.resolve()
        if plan_path.is_relative_to(ROOT):
            parser.error("choose a plan path outside the source checkout")
        try:
            with plan_path.open("x") as stream:
                json.dump(plan, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
        except FileExistsError:
            parser.error("use a new plan path")
        print(sha(plan_path))
    else:
        try:
            plan, raw = admit(args.plan, args.approved_sha256, args.calibration)
            verify_images(plan)
            transport = OpenAITransport(os.environ.get("OPENAI_API_KEY"))
        except (AdapterError, OSError, ValueError, TypeError, KeyError) as error:
            parser.error(str(error))
        raise SystemExit(run_campaign(plan, raw, args.approved_sha256, args.output.resolve(), transport))


if __name__ == "__main__":
    main()
