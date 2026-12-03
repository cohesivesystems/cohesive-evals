"""Prepare individual and carried-forward Load Search workspaces and replay reference ancestry."""

import argparse
import json
from pathlib import Path
import shutil

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run
from relations.runner.run import manifest
from .qualify import BASELINE, REFERENCES, ROOT, install_nested_sdk, patch_chain, setup_files, snapshot


TASKS = ("make-equipment-optional", "equipment-type", "stops", "customer-region", "http-search", "dispatch-note")
CONTROL_TASK = "page-size-error"
CONDITIONS = ("conventional", "cohesive")
GENERATED = {".git", "bin", "obj", "TestResults", "__pycache__"}


def task_text(step, *, control=False):
    """Use the original frozen prompt for step 1 and the committed step prompt thereafter."""
    if control:
        return (ROOT / "relations/sequence/tasks" / f"{CONTROL_TASK}.md").read_text()
    if step == 1:
        config = json.loads((ROOT / "relations/runner/config.v0.1.json").read_text())
        return config["task"] + "\n"
    return (ROOT / "relations/sequence/tasks" / f"{TASKS[step - 1]}.md").read_text()


def setup_patches(step, condition):
    """Return only the new evaluator scaffolding for the current carried-forward step."""
    if step == 3 and condition == "cohesive":
        return [REFERENCES / "03-stops/cohesive-sdk.patch"]
    if step == 4:
        return [REFERENCES / "04-customer-region" / f"{condition}-setup.patch"]
    if step == 5:
        return [REFERENCES / "05-http-search/host.patch"]
    return []


def apply_patches(workspace, patches):
    """Reject incompatible prerequisites instead of overwriting the earlier submission."""
    if patches:
        run("git", "apply", "--check", "--whitespace=error-all", *patches, cwd=workspace)
        run("git", "apply", "--whitespace=error-all", *patches, cwd=workspace)


def copy_candidate(previous, workspace):
    """Copy candidate files only, rejecting symlinks outside ignored generated directories."""
    def ignored(directory, names):
        """Reject symlinks before copying each retained source entry."""
        skipped = set(names) & GENERATED
        for name in set(names) - skipped:
            if (Path(directory) / name).is_symlink():
                raise ValueError(f"Symlink in candidate: {Path(directory) / name}")
        return skipped

    shutil.copytree(previous, workspace, ignore=ignored)


def prepare(output, condition, step, previous=None, *, control=False):
    """Create an isolated file snapshot and a provenance record outside the agent workspace."""
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError("use an evidence directory outside the source checkout")
    if control and (step != 5 or previous is not None):
        raise ValueError("the HTTP control requires the independent step 5 reference")
    if previous is not None:
        if step == 1:
            raise ValueError("step 1 has no previous submission")
        previous = previous.resolve()
        if output.is_relative_to(previous):
            raise ValueError("the next checkpoint must be outside the previous checkpoint")
        prior = json.loads((previous / "prepared.json").read_text())
        if (prior["condition"] != condition or prior["step"] != step - 1
                or prior["task"] != TASKS[step - 2] or prior["mode"] == "control"):
            raise ValueError("previous workspace must be from the same condition and immediately preceding step")
    output.mkdir()
    workspace = output / "workspace"
    if previous is None:
        mode = "control" if control else "independent"
        patches = patch_chain(condition, step, "reference" if control else "baseline") if step > 1 else []
        snapshot(condition, workspace, patches, step)
        if step >= 3 and condition == "cohesive":
            install_nested_sdk(workspace)
        parent = None
    else:
        mode = "carried-forward"
        parent_workspace = previous / "workspace"
        copy_candidate(parent_workspace, workspace)
        parent = manifest(workspace)
        old_destinations = {destination for _, destination in setup_files(condition, step - 1)}
        for source, destination in setup_files(condition, step):
            if destination in old_destinations:
                continue
            target = workspace / destination
            if target.exists():
                raise ValueError(f"Earlier submission already owns setup path {destination}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        patches = setup_patches(step, condition)
        apply_patches(workspace, patches)
        if step == 3 and condition == "cohesive":
            install_nested_sdk(workspace)

    prompt = output / "task.md"
    prompt.write_text(task_text(step, control=control))
    record = {
        "condition": condition, "step": step, "task": CONTROL_TASK if control else TASKS[step - 1],
        "taskSha256": sha(prompt), "mode": mode, "baseRevision": BASELINE,
        "patches": [{"path": str(p.relative_to(ROOT)), "sha256": sha(p)} for p in patches],
        "previousSubmission": parent, "initialWorkspace": manifest(workspace),
    }
    dump(output / "prepared.json", record)
    return workspace


def reference_patches(condition, step):
    """Subtract the prepared ancestry to select only the current reference solution."""
    if step == 1:
        return patch_chain(condition, 2, "baseline")
    baseline_patches = set(patch_chain(condition, step, "baseline"))
    return [patch for patch in patch_chain(condition, step, "reference") if patch not in baseline_patches]


def replay(output):
    """Prove that carrying forward the clean references yields identical scored inputs."""
    if output.is_relative_to(ROOT):
        raise ValueError("use an evidence directory outside the source checkout")
    output.mkdir()
    report = []
    for condition in CONDITIONS:
        parent = None
        for step in range(1, 7):
            independent = output / f"{condition}-{step}-independent"
            independent_workspace = prepare(independent, condition, step)
            carried = output / f"{condition}-{step}-carried"
            carried_workspace = prepare(carried, condition, step, parent)
            if manifest(independent_workspace) != manifest(carried_workspace):
                raise RuntimeError(f"{condition} step {step}: prepared source drift")
            for workspace in (independent_workspace, carried_workspace):
                apply_patches(workspace, reference_patches(condition, step))
            if manifest(independent_workspace) != manifest(carried_workspace):
                raise RuntimeError(f"{condition} step {step}: submitted reference drift")
            report.append({"condition": condition, "step": step,
                           "initialWorkspaceEqual": True, "referenceSubmissionEqual": True})
            parent = carried
    dump(output / "replay.json", {"baseRevision": BASELINE, "checkpoints": report})


def main():
    """Prepare a single candidate or replay the complete paired reference history."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("prepare")
    one.add_argument("output", type=Path)
    one.add_argument("--condition", choices=CONDITIONS, required=True)
    one.add_argument("--step", choices=range(1, 7), type=int, required=True)
    one.add_argument("--previous", type=Path)
    one.add_argument("--control", action="store_true")
    full = commands.add_parser("replay")
    full.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.output, args.condition, args.step, args.previous, control=args.control)
    else:
        replay(args.output.resolve())


if __name__ == "__main__":
    main()
