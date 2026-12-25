"""Replay frozen changes inside disconnected workspaces against the original cancellation grader."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import secrets
import shutil
import sys

from author import IMAGE, options, starter
from measure import ARMS, DOTNET_RELEASE, inputs
from sources import TASK, patch
from author_database import carried_database
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import command, files, participant_command
from cohesive_evals.runtimes import Runtime
from cohesive_evals.runtime import capture

sys.path.insert(0, str(TASK))
import grade

LEAN = Runtime(("build-model",), ("cohesive-runtime", "serve", "/tmp/model.cohesive"))


@contextmanager
def isolated(root, arm, work):
    """Compile and run submissions only in a disposable shell without access to the evaluator."""
    name = "grade-cancellation-" + secrets.token_hex(6)
    launch = participant_command(name, work, IMAGE, False, options(root, arm))
    capture(*launch, "sleep", "infinity")
    try:
        capture("docker", "exec", name, "cp", "-R", "/work", "/tmp/work")
        yield name
    finally:
        capture("docker", "stop", "-t", "1", name)


def attempt(host, folder, label, *args):
    """Record separate build, migration and participant-test failures with local logs."""
    result = command(host, *args, check=False, timeout=240)
    (folder / (label + ".log")).write_text(result.stdout + result.stderr)
    return result.returncode


def check(root, arm, folder, submission):
    """Apply the frozen patch to pristine inputs and restore separately for every schedule."""
    source = starter(root, arm)
    work = folder / "submission"
    dispatch = read_json(submission / "dispatch.json")
    _, _, archive, digest = inputs(root, arm)
    if files(source) != dispatch["source"] or digest != dispatch["database"] or dispatch["arm"] != arm:
        raise ValueError("Mismatched starter or database")
    shutil.copytree(source, work)
    delta = submission / "submission.patch"
    if delta.stat().st_size:
        patch(work, delta)
    runtime = LEAN if arm == "lean-rust" else DOTNET_RELEASE
    result = dict(patch=sha(delta), scenarios=[])
    with isolated(root, arm, work) as host:
        if attempt(host, folder, "build", *runtime.build):
            return dict(result, kind="build", tests="blocked")
        for seed, variant in grade.SCHEDULES:
            with carried_database(host, archive, digest):
                for turn in range(2):
                    if attempt(host, folder, f"upgrade-{seed}-{turn}", "sh", "migrate.sh"):
                        return dict(result, kind="migration", tests="blocked")
                try:
                    record = grade.scenario(host, variant, seed, runtime=runtime)
                except grade.WrongObservation as error:
                    result.update(error.result, seed=seed, variant=variant)
                    break
                result["scenarios"].append(record)
        else:
            result.update(kind="passed")
    # Submitted tests get a fresh shell and can't alter the independently graded build.
    if (work / "test.sh").is_file():
        with isolated(root, arm, work) as host, carried_database(host, archive, digest):
            # The Lean submission documents an upgraded deployment as a prerequisite.
            # Both .NET submissions create their own database or schema from test.sh.
            if arm == "lean-rust":
                if (attempt(host, folder, "test_build", *runtime.build)
                        or attempt(host, folder, "test_setup", "sh", "migrate.sh")):
                    return dict(result, tests="setup")
            code = attempt(host, folder, "tests", "sh", "test.sh")
            result["tests"] = "failed" if code else "passed"
    else:
        result["tests"] = "missing"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("submission", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    record = check(args.inputs.resolve(), args.arm, args.output.resolve(), args.submission.resolve())
    dump(args.output / "grade.json", record)
    print(args.arm, record["kind"], record["tests"], sum(len(s["checks"]) for s in record["scenarios"]))
