"""Build offline workspaces from locks and launch restricted author and grader containers."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess

SDK = "mcr.microsoft.com/dotnet/sdk@sha256:747cbade5bfd918a175ac32f8f1d931edec2c7d0d5397a3de72eaef1ac1f66d2"


def files(root):
    """Identify every ordinary file relative to the participant root."""
    return {f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(root.rglob("*")) if f.is_file()}


def stage_packages(lock, pinned, cache, feed):
    """Copy only packages named in a trusted lockfile to the container's offline restore feed."""
    dependencies = json.loads(lock.read_text())["dependencies"]
    for framework in dependencies.values():
        for name, package in framework.items():
            if package["type"] == "Project":
                continue
            version = package["resolved"]
            filename = f"{name}.{version}.nupkg"
            if Path(filename).name != filename:
                raise ValueError(f"Invalid package identity: {name}")
            source = pinned / filename
            if not source.is_file():
                source = cache / name.lower() / version.lower() / filename.lower()
            shutil.copyfile(source, feed / filename)


def participant_command(container, work, image, writable, extra_args):
    """Give both author controllers the same offline workspace and resource limits."""
    return ["docker", "run", "--rm", "-d", "--name", container, "--network", "none", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1654:1654",
            "--pids-limit", "256", "--memory", "3g", "--cpus", "2",
            "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
            *extra_args, "-v", f"{work}:/work:{'rw' if writable else 'ro'}", "-w", "/work", image]


def command(name, *args, check=True, timeout=120):
    """Run a bounded command in the candidate container and retain output for classification."""
    return subprocess.run(["docker", "exec", "-w", "/tmp/work", name, *args], text=True,
                          capture_output=True, check=check, timeout=timeout)


@contextmanager
def compiled_host(work, *, runtime, environment=None, image=SDK):
    """Build a participant in an isolated SDK container and yield the host and its build result."""
    name = "release-grade-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1654:1654",
        "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
        "-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
        *(option for key,value in (environment or {}).items() for option in ("-e",f"{key}={value}")),
        "-v", f"{work}:/input:ro", image, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
    try:
        subprocess.run(["docker", "exec", name, "mkdir", "/tmp/work"], check=True)
        command(name, "cp", "-R", "/input/.", ".")
        if runtime.prepare:
            command(name, *runtime.prepare)
        build = command(name, *runtime.build, check=False)
        yield name, build
    finally:
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)
