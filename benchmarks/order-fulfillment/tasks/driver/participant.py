"""Stage one isolated authoring workspace and verify its locked dependencies with a cold offline build."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.harness.sandbox import SDK, files, stage_packages

PROJECT = Path("src/Fulfillment.Application")
PUBLIC = ("Directory.Build.props", "global.json", "CONTRACT.md", "schemas.json", "seed.schema.json")


def apply_overlay(work, patch):
    """Apply a checked-in overlay inside the isolated tree, never in the outer Git checkout."""
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=work, check=True,
                   env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(work.parent)))


def stage_native(work):
    """Assemble the locked Domain starter in a new directory for either verification path."""
    benchmark = Path(__file__).resolve().parents[2]
    conditions = benchmark / "conditions"
    source = conditions / "alchemy-native"
    shutil.copytree(conditions / "alchemy", work, ignore=shutil.ignore_patterns("node_modules", "dist"))
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(benchmark / "durability/typescript/native/alchemy" / name, work / name)
    for name in ("tsconfig.json", "README.md"):
        shutil.copyfile(source / name, work / name)
    shutil.copyfile(benchmark / "probes/alchemy-native/host.mjs", work / "src/host.mjs")
    apply_overlay(work, source / "starter.patch")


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
