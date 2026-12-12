"""Qualify offline Docker workspaces for the Load Search evaluation."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture, run
from relations.runner.run import audit, manifest
from .campaign import CONDITIONS, CONTROL_TASK, TASKS, copy_candidate, prepare
from .qualify import ROOT


SDK_IMAGE = (
    "mcr.microsoft.com/dotnet/sdk"
    "@sha256:127d7d4d601ae26b8e04c54efb37e9ce8766931bded0ee59fcd799afd21d6850"
)
PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "NO_PROXY", "ALL_PROXY")


def bind(source, target, writable=False):
    """Mount a resolved directory at one fixed container path."""
    source = source.resolve(strict=True)
    if not source.is_dir() or "," in str(source):
        raise ValueError(f"Unusable Docker bind source: {source}")
    return f"type=bind,source={source},target={target}" + ("" if writable else ",readonly")


def container_options(network):
    """Hold runtime permissions and resource limits constant between conditions."""
    options = [
        "--pull=never", "--network", network, "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--user", f"{os.getuid()}:{os.getgid()}",
        "--cpus", "2", "--memory", "4g", "--pids-limit", "256",
        "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=2g",
        "--env", "DOTNET_CLI_HOME=/tmp/dotnet", "--env", "DOTNET_CLI_TELEMETRY_OPTOUT=1",
        "--env", "NUGET_PACKAGES=/packages", "--env", "NuGetAudit=false",
        "--env", "GIT_CONFIG_NOSYSTEM=1", "--env", "GIT_CONFIG_GLOBAL=/dev/null",
    ]
    # Docker clients can otherwise inject proxy settings from their local config.
    for name in (*PROXIES, *(name.lower() for name in PROXIES)):
        options.extend(("--env", f"{name}="))
    return options


def warm_dependencies(output, condition, step, control):
    """Restore only the trusted baseline online, outside the agent's future workspace."""
    workspace = prepare(output / "trusted-restore", condition, step, control=control)
    packages = output / "package-cache"
    packages.mkdir()
    # The source bind is read-only. Both MSBuild output and CLI state are ephemeral.
    command = (
        "mkdir /tmp/restore && cp -R /workspace/. /tmp/restore/ && cd /tmp/restore && "
        "dotnet restore LoadSearch.slnx --locked-mode --configfile NuGet.config -m:1 -nr:false"
    )
    with (output / "package-restore.log").open("wb") as log:
        run("docker", "run", "--rm", *container_options("bridge"),
            "--mount", bind(workspace, "/workspace"), "--mount", bind(packages, "/packages", writable=True),
            SDK_IMAGE, "/bin/sh", "-c", command,
            stdout=log, stderr=subprocess.STDOUT, timeout=240)
    return packages


def package_hash(packages):
    """Fingerprint the exact readonly package tree used for both execution phases."""
    return hashlib.sha256(
        json.dumps(manifest(packages), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def inspect_isolation(container, workspace, packages):
    """Attest the running container's permissions using the Docker daemon state."""
    host = json.loads(capture("docker", "inspect", "--format", "{{json .HostConfig}}", container))
    mounts = json.loads(capture("docker", "inspect", "--format", "{{json .Mounts}}", container))
    user = capture("docker", "inspect", "--format", "{{.Config.User}}", container)
    expected_mounts = {"/workspace": (str(workspace.resolve()), True), "/packages": (str(packages.resolve()), False)}
    observed_mounts = {mount["Destination"]: (mount["Source"], mount["RW"]) for mount in mounts}
    if (len(mounts) != 2 or observed_mounts != expected_mounts or any(mount["Type"] != "bind" for mount in mounts)
            or host["NetworkMode"] != "none" or not host["ReadonlyRootfs"] or host["Privileged"]
            or host["CapDrop"] != ["ALL"] or host.get("CapAdd")
            or host["SecurityOpt"] != ["no-new-privileges"]
            or (host["Memory"], host["PidsLimit"], host["NanoCpus"]) != (4 * 1024 ** 3, 256, 2_000_000_000)
            or user != f"{os.getuid()}:{os.getgid()}" or user.startswith("0:")):
        raise AdapterError("infrastructure", "Running container does not match the offline workspace profile")
    return {
        "network": host["NetworkMode"], "readOnlyRoot": host["ReadonlyRootfs"],
        "mounts": {destination: {"writable": writable} for destination, (_, writable) in observed_mounts.items()},
        "user": user, "capabilitiesDropped": host["CapDrop"], "securityOptions": host["SecurityOpt"],
        "memoryBytes": host["Memory"], "pidsLimit": host["PidsLimit"], "nanoCpus": host["NanoCpus"],
    }


@contextmanager
def offline_container(workspace, packages, env):
    """Expose one isolated command workspace and stop the auto-removed container on exit."""
    name = f"relations-eval-{uuid4().hex}"
    run("docker", "run", "--detach", "--init", "--rm", "--name", name, *container_options("none"),
        "--mount", bind(workspace, "/workspace", writable=True),
        "--mount", bind(packages, "/packages"), "--workdir", "/workspace",
        SDK_IMAGE, "sleep", "infinity", env=env, stdout=subprocess.PIPE)
    try:
        yield name, inspect_isolation(name, workspace, packages)
    finally:
        run("docker", "stop", "--time", "0", name, stdout=subprocess.PIPE)


@dataclass
class Session:
    """A live Docker workspace with logs and candidate metadata on the host."""

    container: str
    output: Path
    settings: dict

    def command(self, label, *arguments, timeout=180, allow_failure=False):
        """Capture output on the host and leave nonzero shell exits observable if requested."""
        log = self.output / f"{label}.log"
        with log.open("wb") as stream:
            try:
                run("docker", "exec", self.container, *arguments, stdout=stream, stderr=subprocess.STDOUT,
                    timeout=timeout)
            except AdapterError as error:
                cause = error.__cause__
                if allow_failure and isinstance(cause, subprocess.CalledProcessError):
                    return cause.returncode, log
                raise
        return 0, log

    def text(self, label, *arguments):
        """Read a bounded evaluator setup command's text output."""
        _, log = self.command(label, *arguments)
        return log.read_text().strip()


@contextmanager
def open_workspace(prepared, output):
    """Audit, copy and initialize exactly one pristine candidate workspace."""
    prepared = prepared.resolve(strict=True)
    output = output.resolve()
    if output.is_relative_to(ROOT) or output.is_relative_to(prepared) or prepared.is_relative_to(output):
        raise ValueError("choose a fresh evidence directory outside the source and prepared directories")
    metadata_path = prepared / "prepared.json"
    metadata = json.loads(metadata_path.read_text())
    condition, step, task = metadata["condition"], metadata["step"], metadata["task"]
    control = metadata["mode"] == "control"
    if (condition not in CONDITIONS or step not in range(1, 7)
            or task != (CONTROL_TASK if control else TASKS[step - 1]) or (control and step != 5)):
        raise ValueError("invalid prepared checkpoint identity")
    if sha(prepared / "task.md") != metadata["taskSha256"]:
        raise ValueError("prepared prompt hash changed")
    if os.getuid() == 0:
        raise ValueError("run the sandbox controller as a non-root host user")

    image_id = capture("docker", "image", "inspect", "--format", "{{.Id}}", SDK_IMAGE)
    output.mkdir()
    shutil.copy2(metadata_path, output / "prepared.json")
    shutil.copy2(prepared / "task.md", output / "task.md")
    workspace = output / "workspace"
    copy_candidate(prepared / "workspace", workspace)
    config = json.loads((ROOT / "relations/runner/config.v0.1.json").read_text())
    if manifest(workspace) != metadata["initialWorkspace"] or not audit(
            workspace, config, condition, False, output / "workspace-audit.log"):
        raise ValueError("prepared workspace changed or failed its leakage audit")

    packages = warm_dependencies(output, condition, step, control)
    canary = output / "private-canary"
    canary.write_text("Evaluation-side filesystem sentinel.\n")
    env = dict(os.environ, COHESIVE_SANDBOX_CANARY="must-stay-outside-container")
    with offline_container(workspace, packages, env) as (container, isolation):
        settings = {
            "condition": condition, "step": step, "task": task, "preparedSha256": sha(metadata_path),
            "image": SDK_IMAGE, "imageId": image_id, "isolation": isolation,
            "packageCacheSha256": package_hash(packages),
        }
        session = Session(container, output, settings)
        session.command("isolation-probes", "/bin/sh", "-ec", """
            test -z "${COHESIVE_SANDBOX_CANARY+x}"
            test ! -e "$1"
            test ! -e /prepared.json
            test ! -e /task.md
            test ! -e /var/run/docker.sock
            test ! -e /workspace/.git
            test "$(id -u)" != 0
            test -z "$(sed -n '2p' /proc/net/route)"
            if touch /sandbox-root-write-probe 2>/dev/null; then exit 1; fi
            if touch /packages/cache-write-probe 2>/dev/null; then exit 1; fi
            touch /workspace/.sandbox-write-probe
            rm /workspace/.sandbox-write-probe
            """, "probe", str(canary))
        session.command("git-init", "git", "init", "--quiet", "--initial-branch=main")
        session.command("git-add", "git", "add", ".")
        session.command(
            "git-commit", "env", "GIT_AUTHOR_DATE=2000-01-01T00:00:00Z", "GIT_COMMITTER_DATE=2000-01-01T00:00:00Z",
            "git", "-c", "user.name=Evaluation Runner", "-c", "user.email=eval@invalid.local",
            "commit", "--quiet", "-m", "Prepared checkpoint")
        settings["standaloneGitHead"] = session.text("git-head", "git", "rev-parse", "HEAD")
        settings["sdk"] = session.text("dotnet-version", "dotnet", "--version")
        yield session


def smoke(prepared, output):
    """Prove one pristine prepared checkpoint builds offline without seeing private fixtures."""
    with open_workspace(prepared, output) as session:
        session.command(
            "restore", "dotnet", "restore", "LoadSearch.slnx", "--locked-mode", "--configfile", "NuGet.config", "-m:1")
        session.command("build", "dotnet", "build", "LoadSearch.slnx", "--no-restore", "-m:1")
        session.command("visible-tests", "dotnet", "test", "LoadSearch.slnx", "--no-restore", "--no-build", "-m:1")
    # Compiler outputs are disposable; audit the same source set the next
    # checkpoint or grader would receive.
    source_after = session.output / "source-after"
    copy_candidate(session.output / "workspace", source_after)
    metadata = json.loads((session.output / "prepared.json").read_text())
    config = json.loads((ROOT / "relations/runner/config.v0.1.json").read_text())
    if manifest(source_after) != metadata["initialWorkspace"] or not audit(
            source_after, config, metadata["condition"], False, session.output / "post-workspace-audit.log"):
        raise AdapterError("infrastructure", "Offline smoke commands changed the candidate source")
    dump(session.output / "sandbox.json", {
        **session.settings,
        "checks": {"filesystem": True, "hostEnvironment": True, "network": True, "dependencyRestore": True,
                   "solutionBuild": True, "visibleTests": True, "sourceUnchanged": True},
    })


def matrix(output):
    """Exercise both conditions at all six checkpoints and at the HTTP control."""
    if output.is_relative_to(ROOT):
        raise ValueError("choose a fresh evidence directory outside the source checkout")
    output.mkdir()
    runs = []
    for condition in CONDITIONS:
        for step, control in [(step, False) for step in range(1, 7)] + [(5, True)]:
            name = f"{condition}-{'control' if control else step}"
            prepared = output / f"{name}-prepared"
            result = output / name
            prepare(prepared, condition, step, control=control)
            smoke(prepared, result)
            runs.append(json.loads((result / "sandbox.json").read_text()))
            print(f"{name}: confined, offline build and visible tests passed", flush=True)
    dump(output / "matrix.json", {"runs": runs})


def main():
    """Run offline workspace qualification without contacting a model service."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    single = commands.add_parser("smoke")
    single.add_argument("prepared", type=Path)
    single.add_argument("output", type=Path)
    all_checkpoints = commands.add_parser("matrix")
    all_checkpoints.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "smoke":
        smoke(args.prepared, args.output)
    else:
        matrix(args.output.resolve())


if __name__ == "__main__":
    main()
