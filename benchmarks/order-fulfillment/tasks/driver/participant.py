"""Stage one isolated authoring workspace and verify its locked dependencies with a cold offline build."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

SDK = "mcr.microsoft.com/dotnet/sdk@sha256:747cbade5bfd918a175ac32f8f1d931edec2c7d0d5397a3de72eaef1ac1f66d2"
PROJECT = Path("src/Fulfillment.Application")
PUBLIC = ("Directory.Build.props", "global.json", "CONTRACT.md", "schemas.json", "seed.schema.json")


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


def stage(host, output, *, cache, cohesive):
    """Export public source and an allowlisted feed. NuGet validates content against the original lockfile."""
    output.mkdir(parents=True, exist_ok=False)
    for name in PUBLIC:
        shutil.copyfile(host / name, output / name)
    if any(p.is_symlink() for p in (host / "src").rglob("*") if "bin" not in p.parts and "obj" not in p.parts):
        raise ValueError("Source links are outside the admitted participant format")
    shutil.copytree(host / "src", output / "src", ignore=shutil.ignore_patterns("bin", "obj"))
    feed = output / "packages"
    feed.mkdir()
    for lock in (output / "src").rglob("packages.lock.json"):
        stage_packages(lock, host / "packages", cache, feed)
    if cohesive:
        manifest = json.loads((host / "dependency-manifest.json").read_text())
        for item in manifest["packages"]:
            filename = item["file"]
            # The common shell may build and test with Assurance and Simulation.
            # The host owns semantic inspection, its exporter and its executable.
            if not filename.startswith(("Cohesive.Assurance.", "Cohesive.Transitions.Assurance.", "Cohesive.Simulation.")):
                continue
            source = host / "packages" / filename
            if Path(filename).name != filename or hashlib.sha256(source.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError(f"Verification package hash mismatch: {filename}")
            shutil.copyfile(source, feed / filename)
    (output / "NuGet.config").write_text(
        '<configuration><packageSources><clear/><add key="offline" value="packages"/>'
        '</packageSources></configuration>\n')


def cold_build(workspace):
    """Use a disposable copy to test cold restore without changing the frozen authoring input."""
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch).resolve() / "work"
        shutil.copytree(workspace, work)
        args = ["docker", "run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "3g",
                "--cpus", "2", "--user", "1654:1654", "--tmpfs", "/tmp:rw,exec,mode=1777",
                "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
                "-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
                "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1", "-v", f"{work}:/work", "-w", "/work", SDK]
        # Keep the bind mount writable by the unprivileged SDK user on Linux hosts.
        for p in [work, *work.rglob("*")]:
            p.chmod(0o777 if p.is_dir() else 0o666)
        result = subprocess.run([*args, "dotnet", "build", str(PROJECT), "-m:1", "-p:RestoreLockedMode=true"],
                                text=True, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired_host", type=Path)
    parser.add_argument("arms", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".nuget/packages")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    manifests = {}
    for arm in ("conventional", "cohesive", "cohesive-mcp"):
        host = args.paired_host / arm if arm == "conventional" else args.arms / arm
        workspace = args.out / arm
        stage(host, workspace, cache=args.cache, cohesive=arm != "conventional")
        manifests[arm] = files(workspace)
        (args.out / f"{arm}-build.log").write_text(cold_build(workspace))
    if manifests["cohesive"] != manifests["cohesive-mcp"]:
        raise RuntimeError("The Cohesive authoring inputs differ")
    (args.out / "inputs.json").write_text(json.dumps(manifests, indent=2) + "\n")
