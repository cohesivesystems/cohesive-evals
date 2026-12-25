"""Exercise one frozen Search.cs in a fresh disconnected .NET and database sandbox."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

from author import ARMS, ROOT, materialize
from participant import SDK, stage_packages
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import IMAGE
from cohesive_evals.runtime import capture

MONGO = "mongo:8.0"


def service(stack, *args):
    """Start a disposable service with no published ports and register volume cleanup."""
    name = "mv-" + uuid.uuid4().hex
    capture("docker", "run", "-d", "--name", name, *args)
    stack.callback(capture, "docker", "rm", "-fv", name)
    return name


def ready(container, *command):
    """Wait for the TCP service, failing as infrastructure if it never becomes ready."""
    for _ in range(50):
        if subprocess.run(["docker", "exec", container, *command], capture_output=True, timeout=5).returncode == 0:
            return
        time.sleep(.2)
    raise RuntimeError("Database readiness deadline")


def exercise(stack, work, feed, output, arm, stage, *, node_mounts=(), extra_checks=(), mode="reference", reopen=False):
    """Run the trusted project in tmpfs with only the submitted source substituted."""
    pg = service(stack, "--network", "none", "-e", "POSTGRES_PASSWORD=fixture-only", IMAGE)
    network = f"container:{pg}"
    mongo = service(stack, "--network", network, MONGO)
    ready(pg, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
    ready(mongo, "mongosh", "--quiet", "--eval", "db.runCommand({ping:1})")
    capture("docker", "exec", pg, "createdb", "-U", "postgres", "pilot")
    host = service(stack, "--network", network, "--read-only", "--cap-drop", "ALL",
                   "--security-opt", "no-new-privileges", "--user", "1654:1654", "--memory", "3g",
                   "--cpus", "2", "--pids-limit", "256", "--tmpfs", "/tmp:rw,exec,mode=1777",
                   "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700", "-v", f"{feed}:/feed:ro",
                   "-v", f"{work}:/input:ro", "-w", "/tmp", *node_mounts, SDK, "sleep", "infinity")
    capture("docker", "exec", host, "cp", "-r", "/input", "/tmp/job")
    props = [f"-p:Variant={arm}", f"-p:Stage={stage}", "-p:NuGetAudit=false"]
    operations = {
        "restore": ["restore", "--locked-mode", "--source", "/feed", *props],
        "build": ["build", "--no-restore", "-c", "Release", *props],
        "runtime": ["bin/Release/net10.0/LoadSearch.dll", "5432", "27017", "pilot"],
    }
    if stage == 7:
        operations["runtime"].append(mode)
    if node_mounts:
        operations = {"typescript": ["/node_modules/typescript/bin/tsc", "-p", "node"], **operations}
    for kind, arguments in operations.items():
        log = output / (kind + ".log")
        executable = "node" if kind == "typescript" else "dotnet"
        with log.open("w") as stream:
            result = subprocess.run(["docker", "exec", "-w", "/tmp/job", host, "timeout", "-k", "3",
                                     "100", executable, *arguments], stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=115)
        if result.returncode:
            if kind == "runtime" and "NotSupportedException: Unrecognized source instrumentation" in log.read_text():
                return dict(kind="unsupported")
            return dict(kind=kind, exitCode=result.returncode)
    record = classify(json.loads(log.read_text()), stage, extra_checks)
    if reopen and record["kind"] == "passed":
        # Keep the isolated stores alive, but discard the first process's in-memory state.
        log = output / "reopen.log"
        with log.open("w") as stream:
            result = subprocess.run(["docker", "exec", "-w", "/tmp/job", host, "timeout", "-k", "3",
                                     "100", "dotnet", *operations["runtime"][:-1], "reopen"],
                                    stdout=stream, stderr=subprocess.STDOUT, timeout=115)
        if result.returncode:
            return dict(kind="runtime", phase="reopen", exitCode=result.returncode)
        record["reopened"] = json.loads(log.read_text()) == {"reopened": True}
        if not record["reopened"]:
            record["kind"] = "readback"
    return record


def classify(verdicts, stage, extra_checks=()):
    """Accept behavioral evidence only for the exact cumulative obligation set."""
    if stage == 7:
        from importlib import import_module
        checks = import_module("relations.sequence.materialized-view.twelve.qualify").CHECKS + extra_checks
        failed = verdicts["failed"]
        prefix = checks if failed is None else checks[:checks.index(failed)]
        if verdicts["passed"] != list(prefix):
            raise ValueError("Unexpected twelve-input schedule")
        return dict(kind="passed" if failed is None else "behavior", verdicts=verdicts)
    expected = {v["id"] for v in read_json(ROOT / "scorer/obligations.json").values() if v["stage"] <= stage}
    if set(verdicts) != expected or not all(isinstance(v, str) for v in verdicts.values()):
        raise ValueError("Missing or unexpected verdicts")
    return dict(kind="passed" if set(verdicts.values()) == {"passed"} else "behavior", verdicts=verdicts)


def grade(output, arm, stage, source=None):
    """Grade a frozen candidate or a stage-stripped reference calibration in a new directory."""
    output.mkdir()
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        work, feed = tmp / "work", tmp / "feed"
        work.mkdir()
        feed.mkdir()
        shutil.copy(ROOT / "LoadSearch.csproj", work)
        case = ROOT / "twelve" if stage == 7 else ROOT
        shutil.copy(case / "Contract.cs", work)
        lock = work / "packages.lock.json"
        shutil.copy(ROOT / "locks" / f"{arm}.json", lock)
        stage_packages(lock, ROOT / "sdk", Path.home() / ".nuget/packages", feed)
        shutil.copytree(case / "scorer", work / "scorer", ignore=shutil.ignore_patterns("__pycache__", "*.py"))
        if stage == 7:
            shutil.copy(ROOT / "scorer/Probe.cs", work / "scorer")
        (work / "references").mkdir()
        target = work / "references" / f"{arm}.cs"
        if source is None:
            target.write_text(materialize(case / "references" / target.name, stage))
        else:
            shutil.copyfile(source, target)
        images = {image: capture("docker", "image", "inspect", image, "--format", "{{.Id}}")
                  for image in (IMAGE, MONGO, SDK)}
        record = dict(arm=arm, stage=stage, calibration=source is None, source=sha(target), images=images)
        try:
            record.update(exercise(stack, work, feed, output, arm, stage))
        except Exception as error:
            dump(output / "grade.json", dict(record, kind="infrastructure", error=type(error).__name__))
            raise
        dump(output / "grade.json", record)
        return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("stage", type=int, choices=range(1, 8))
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print(grade(args.output, args.arm, args.stage, args.source)["kind"])
