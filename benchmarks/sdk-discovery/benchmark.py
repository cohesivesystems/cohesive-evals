"""Stage isolated fulfillment discovery tasks, grade submissions and qualify the behavioral oracles."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from prepare import BASE, CATALOG, DOCS, WIRE, ROOT, files, verify_packages
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import compiled_host, command
from cohesive_evals.runtimes import Runtime

TASKS = ROOT / "domains/order-fulfillment/tasks"
RESTART = ROOT.parents[1] / "experiments/sdk-discovery-v2.json"
# Markers locate possible evidence for human review. They never award adoption.
MARKERS = {
    "reservation": "Requires",
    "dispatch": "OrderBy",
    "access": "IdentityServiceInvocationAuthorization",
    "recovery": "BindIdempotentJson",
    "placement": "CompileExecutable",
    "verification": "TransitionAssurance",
}
ARMS = ("baseline", "guides", "combined")
RUNTIME = Runtime(listen=(), prepare=("dotnet", "restore", "--locked-mode"),
                  build=("dotnet", "build", "--no-restore", "-p:OutputType=Exe", "-v:q"),
                  program=("dotnet", "bin/Debug/net10.0/Fulfillment.dll"))


def verify(inputs):
    """Reject stale fixtures, changed tool files and missing packages before dispatch or grading."""
    manifest = read_json(inputs / "inputs.json")
    actual = files(inputs)
    actual.pop("inputs.json")
    if "tools" in manifest:
        expected = read_json(RESTART)["inputs"]
        if sha(inputs / "inputs.json") != expected or manifest["files"] != actual:
            raise ValueError("Restart discovery fixture drift")
        return
    if manifest != dict(base=BASE, sdk=CATALOG, docs=DOCS, wire=WIRE, files=actual):
        raise ValueError("Discovery fixture drift")


def stage(inputs, work, task, arm):
    """Copy only public inputs for one task. Keep checks, references and scoring hints outside."""
    if task not in MARKERS or arm not in ARMS:
        raise ValueError("Unknown task or condition")
    shutil.copytree(inputs / ("baseline" if arm == "baseline" else "guides"), work)
    for path in (TASKS / task).glob("Domain.cs"):
        shutil.copyfile(path, work / path.name)
    packet = (TASKS / task / "task.md").read_text() + """
Work in /work. Use the installed Cohesive SDK where appropriate. The project builds
with dotnet build and its local NuGet feed. Put production code in Solution.cs only,
without a namespace. You may put optional checks under tests/. Do not edit starter files.
Inspect the Markdown files inside the local packages for offline help.
"""
    if arm == "combined":
        packet += "The cohesive command and Cohesive MCP tools are available locally.\n"
    (work / "task.md").write_text(packet)
    return packet


def inspect_source(work, task):
    """Measure physical, nonblank participant C# lines, excluding generated and supplied code."""
    source = work / "Solution.cs"
    production = source.read_text().splitlines() if source.is_file() else []
    tests = [path for path in (work / "tests").rglob("*.cs")
             if not {"obj", "bin"}.intersection(path.relative_to(work).parts)]
    return dict(productionLoc=sum(bool(line.strip()) for line in production),
                testLoc=sum(bool(line.strip()) for path in tests for line in path.read_text().splitlines()),
                reviewLines=[i for i, line in enumerate(production, 1) if MARKERS[task] in line],
                sourceSha256=sha(source) if source.is_file() else None)


def grade(inputs, task, submission):
    """Rebuild only Solution.cs against trusted inputs, distinguishing setup, build and runtime errors."""
    if not submission.is_file() or submission.is_symlink():
        return dict(status="missing")
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve() / "work"
        stage(inputs, work, task, "guides")
        shutil.copyfile(submission, work / "Solution.cs")
        checks = (TASKS / task / "Check.cs").read_text()
        # Insert before any helper types, after top-level using directives.
        lines = checks.splitlines(keepends=True)
        first = next(i for i, line in enumerate(lines) if not line.startswith("using "))
        lines.insert(first, 'void Check(string id, bool ok) => Console.WriteLine($"CHECK {id} {ok}");\n')
        (work / "Program.cs").write_text("".join(lines))
        try:
            with compiled_host(work, runtime=RUNTIME) as (host, build):
                if build.returncode:
                    return dict(status="build", diagnostic=(build.stdout + build.stderr)[-2400:])
                run = command(host, *RUNTIME.program, check=False, timeout=30)
        except subprocess.TimeoutExpired as error:
            # Restore and container startup are evaluator prerequisites, independent of submission code.
            if "restore" in error.cmd or "cp" in error.cmd:
                return dict(status="setup", diagnostic="Fixture preparation timed out")
            return dict(status="timeout", command=error.cmd[-1])
        except (OSError, subprocess.CalledProcessError) as error:
            return dict(status="setup", diagnostic=str(error))
        if run.returncode:
            return dict(status="runtime", diagnostic=run.stderr[-1200:])
        expected = [line.split('"')[1] for line in lines if line.startswith('Check("')]
        results = [line.split() for line in run.stdout.splitlines() if line.startswith("CHECK ")]
        if not expected or [row[1:2] for row in results] != [[key] for key in expected]:
            return dict(status="invalid-output")
        failed = [row[1] for row in results if row[2:] != ["True"]]
        return dict(status="failed" if failed else "passed", checks=expected, failed=failed)


def qualify(inputs):
    """Require all SDK controls to pass and each deliberate defect to fail its specific check."""
    verify(inputs)
    verify_packages(inputs)

    def run(task):
        """Exercise one reference and a single-fault copy in separate cold containers."""
        reference = TASKS / task / "Reference.cs"
        result = grade(inputs, task, reference)
        print(json.dumps([task, result]), flush=True)
        if result["status"] != "passed":
            return False
        old, new, check = read_json(TASKS / task / "mutation.json")
        source = reference.read_text()
        if source.count(old) != 1:
            raise ValueError(f"Stale mutation for {task}")
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / "Solution.cs"
            copy.write_text(source.replace(old, new))
            mutant = grade(inputs, task, copy)
        print(json.dumps([task, "mutant", mutant]), flush=True)
        return mutant["status"] == "failed" and check in mutant["failed"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, MARKERS))
    control = grade(inputs, "reservation", ROOT / "Manual.cs")
    print(json.dumps(["manual", control]))
    if not all(results) or control["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["qualify"])
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    qualify(args.inputs.resolve())
