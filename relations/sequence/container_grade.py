"""Score one audited agent submission in an offline .NET and Python container."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture, run
from relations.runner.run import manifest
from .campaign import copy_candidate
from .qualify import ORACLE, ROOT
from .sandbox import bind, container_options, package_hash


RECIPE = Path(__file__).with_name("scoring.Dockerfile")


def build_image():
    """Build from an empty context so no repository files enter an image layer."""
    with TemporaryDirectory(prefix="relations-score-build-") as empty:
        return capture("docker", "build", "--quiet", "--file", RECIPE, empty, timeout=360)


def copy_evaluator(destination):
    """Stage only the scorer's Python dependencies, old contract, and private C# checks."""
    relative = (
        "cohesive_evals/__init__.py", "cohesive_evals/errors.py", "cohesive_evals/evidence.py",
        "cohesive_evals/http_client.py", "cohesive_evals/runtime.py",
        "relations/runner/run.py", "relations/runner/config.v0.1.json",
        "relations/sequence/grade.py", "relations/sequence/qualify.py", "relations/sequence/campaign.py",
        "relations/sequence/http_checks.py",
    )
    for name in relative:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    project = ORACLE / "src/LoadSearch.Oracle"
    shutil.copytree(project, destination / project.relative_to(ROOT), ignore=shutil.ignore_patterns("bin", "obj"))


def score(agent_output, output, image):
    """Validate the captured submission and score a copy without mounting the host checkout."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("use an immutable local scoring image ID")
    if os.getuid() == 0:
        raise ValueError("run the scoring controller as a non-root host user")
    image_id = capture("docker", "image", "inspect", "--format", "{{.Id}}", image)
    if image_id != image:
        raise ValueError("scoring image ID mismatch")
    agent_output = agent_output.resolve(strict=True)
    output = output.resolve()
    if output.is_relative_to(ROOT) or output.is_relative_to(agent_output) or agent_output.is_relative_to(output):
        raise ValueError("choose an independent evidence directory outside the checkout")
    record_path = agent_output / "agent.json"
    record = json.loads(record_path.read_text())
    if record["status"] != "valid":
        raise ValueError("only grade an audited submission")
    prepared = agent_output / "prepared.json"
    packages = agent_output / "package-cache"
    if (sha(prepared) != record["workspace"]["preparedSha256"]
            or package_hash(packages) != record["workspace"]["packageCacheSha256"]):
        raise ValueError("submission metadata or package cache changed after execution")

    output.mkdir()
    candidate = output / "candidate"
    candidate.mkdir()
    shutil.copy2(prepared, candidate / "prepared.json")
    shutil.copy2(agent_output / "task.md", candidate / "task.md")
    copy_candidate(agent_output / "source-after", candidate / "workspace")
    if manifest(candidate / "workspace") != record["sourceAfter"]:
        raise ValueError("submitted source changed after its audit")

    evaluator = output / "evaluator"
    copy_evaluator(evaluator)
    evidence = output / "reports"
    evidence.mkdir()
    preflight = (
        'test -z "$(sed -n \'2p\' /proc/net/route)" && test "$(id -u)" != 0 && '
        'test ! -e /var/run/docker.sock && '
        'timeout --kill-after=2s 285s python3 -B -m relations.sequence.grade /candidate /reports/grade'
    )
    with (output / "container.log").open("wb") as log:
        result = 0
        try:
            run("docker", "run", "--rm", "--init", *container_options("none"),
                "--mount", bind(candidate, "/candidate"), "--mount", bind(evaluator, "/evaluator"),
                "--mount", bind(evidence, "/reports", writable=True), "--mount", bind(packages, "/packages"),
                "--workdir", "/evaluator", image, "/bin/sh", "-ec", preflight,
                stdout=log, stderr=subprocess.STDOUT, timeout=300)
        except AdapterError as error:
            if not isinstance(error.__cause__, subprocess.CalledProcessError) or error.__cause__.returncode != 2:
                raise
            result = 2
    if not (evidence / "grade/grade.json").is_file():
        raise AdapterError("infrastructure", "Scoring container returned no grade record")
    dump(output / "scoring.json", {
        "scoringImage": image, "scoringRecipeSha256": sha(RECIPE), "network": "none",
        "agentRecordSha256": sha(record_path), "graderSource": manifest(evaluator),
        "gradeSha256": sha(evidence / "grade/grade.json"), "exitCode": result,
    })
    return result


def main():
    """Build the disposable scoring image or run the private grader."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("image")
    grade = commands.add_parser("score")
    grade.add_argument("agent_output", type=Path)
    grade.add_argument("output", type=Path)
    grade.add_argument("--image", required=True)
    args = parser.parse_args()
    if args.command == "image":
        print(build_image())
    else:
        raise SystemExit(score(args.agent_output, args.output, args.image))


if __name__ == "__main__":
    main()
