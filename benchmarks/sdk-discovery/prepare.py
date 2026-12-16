"""Build one offline SDK and vary only Markdown and tool availability for discovery trials."""

import argparse
from pathlib import Path
import sys
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cohesive_evals.harness.sandbox import files, stage_packages
from cohesive_evals.evidence import dump, sha

ROOT = Path(__file__).resolve().parent
BASE = "06d781866cc52400cc22f946cb5eb1e91853abfe"
CATALOG = "bb2f8e534d77407a2228d20f229f5f0193aaf1d6"
WIRE = "b18fe1952bd87a4d915c9c7f446826cf72fc02e0"
DOCS = "494680f2bdc0e8cf7e969a7328d9afd71ce7623e"
VERSION = "0.1.0-eval.discovery246"
PACKAGES = """Cohesive Cohesive.Relations Cohesive.Transitions Cohesive.Processes Cohesive.Configuration
Cohesive.Integrations Cohesive.Assurance Cohesive.Transitions.Assurance Cohesive.AI Cohesive.Identity
Cohesive.Storage Cohesive.Api Cohesive.Api.Execution Cohesive.Adapters.AzureStorage
Cohesive.Adapters.DurableTask""".split()
DIRECT = ("Cohesive.Transitions.Assurance", "Cohesive.Integrations", "Cohesive.Adapters.DurableTask")


def source(repo, folder):
    """Export pinned SDK sources with the companion patches, failing on any context drift."""
    archive = folder.parent / "sdk.tar"
    folder.mkdir()
    subprocess.run(["git", "archive", "-o", archive, CATALOG], cwd=repo, check=True)
    subprocess.run(["tar", "-xf", archive], cwd=folder, check=True)
    for revision in (DOCS, WIRE):
        patch = subprocess.check_output(["git", "diff", BASE, revision], cwd=repo)
        subprocess.run(["git", "apply", "-C1", "-"], input=patch, cwd=folder, check=True)


def build(src, feed, tools):
    """Pack the common runtime once and publish both optional discovery tools."""
    for name in PACKAGES + ["Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"]:
        project = src / ("adapters" if name.startswith("Cohesive.Adapters.") else "") / name
        action = ["pack", "-o", feed] if name in PACKAGES else ["publish", "-o", tools / name]
        subprocess.run(["dotnet", action[0], project, *action[1:], "-c", "Release", "-v:q",
                        "-p:NuGetAudit=false", f"-p:Version={VERSION}", f"-p:PackageVersion={VERSION}"],
                       check=True, cwd=src)


def baseline(repo, package, destination, version=VERSION):
    """Keep every non-Markdown payload unchanged and restore pre-audit package help."""
    name = package.name.removesuffix(f".{version}.nupkg")
    folder = "src/" + ("adapters/" if name.startswith("Cohesive.Adapters.") else "") + name
    with ZipFile(package) as original, ZipFile(destination, "w") as output:
        for entry in original.infolist():
            data = original.read(entry)
            if entry.filename.endswith(".md"):
                path = f"{folder}/{entry.filename}"
                if entry.filename in {"rooted-view.md", "query-export.md", "processes.md", "durable-execution.md",
                                      "machine-replay.md", "caller-authorization.md", "transition-admission.md"}:
                    continue
                data = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=repo)
            output.writestr(entry, data)


def restore(folder, feed, version=VERSION, dependencies="https://api.nuget.org/v3/index.json"):
    """Resolve a fresh package graph, then retain its lock and only locked offline dependencies."""
    folder.mkdir()
    project = folder / "Fulfillment.csproj"
    refs = [f'    <PackageReference Include="{name}" Version="[{version}]" />' for name in DIRECT]
    project.write_text((ROOT / "project.xml").read_text().replace("<!-- dependencies -->", "\n".join(refs)))
    cache = folder.parent / (folder.name + "-cache")
    subprocess.run(["dotnet", "restore", project, "--source", feed, "--source", dependencies,
                    "--packages", cache, "--use-lock-file", "-p:RestoreLockedMode=false", "-p:NuGetAudit=false"], check=True)
    shutil.rmtree(folder / "obj")
    (folder / "packages").mkdir()
    stage_packages(folder / "packages.lock.json", feed, cache, folder / "packages")
    shutil.copyfile(ROOT / "NuGet.config", folder / "NuGet.config")


def verify_packages(output):
    """Fail if dependency selection or any non-document package member differs across arms."""
    original = output / "baseline/packages"
    updated = output / "guides/packages"
    if set(files(original)) != set(files(updated)):
        raise ValueError("Package inventory differs")
    for path in original.iterdir():
        other = updated / path.name
        if sha(path) == sha(other):
            continue
        with ZipFile(path) as left, ZipFile(other) as right:
            for name in set(left.namelist()) | set(right.namelist()):
                if not name.endswith(".md") and left.read(name) != right.read(name):
                    raise ValueError(f"Non-document change in {path.name}/{name}")


def prepare_restart(repo, output, feed, transfer, previous):
    """Use the qualified service SDK and published tools with the same historical Markdown control."""
    from cohesive_evals.evidence import read_json

    plan = read_json(ROOT.parents[1] / "experiments/fulfillment-transfer-v2.json")
    if sha(feed / "dependency-manifest.json") != plan["manifest"]:
        raise ValueError("Unexpected SDK release")
    if sha(previous / "inputs.json") != read_json(ROOT / "qualification.json")["manifestSha256"]:
        raise ValueError("Unexpected prior discovery inputs")
    manifest = read_json(feed / "dependency-manifest.json")
    version = manifest["packageVersion"]
    output.mkdir(parents=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for folder in ("baseline", "guides", "dependencies", "export"):
            (root / folder).mkdir()
        # Supply only the previous third-party dependencies. Mixing SDK feeds could hide drift.
        old = read_json(previous / "inputs.json")["files"]
        for path in (previous / "guides/packages").glob("*.nupkg"):
            if not path.name.startswith("Cohesive."):
                if sha(path) != old[path.relative_to(previous).as_posix()]:
                    raise ValueError(f"Changed offline dependency {path.name}")
                shutil.copyfile(path, root / "dependencies" / path.name)
        for package in manifest["packages"]:
            name = package["file"]
            if sha(feed / name) != package["sha256"]:
                raise ValueError(f"Changed release asset {name}")
        for name in PACKAGES:
            package = feed / f"{name}.{version}.nupkg"
            shutil.copyfile(package, root / "guides" / package.name)
            baseline(repo, package, root / "baseline" / package.name, version)
        for arm in ("baseline", "guides"):
            restore(root / f"{arm}-work", root / arm, version, root / "dependencies")
            shutil.move(root / f"{arm}-work", output / arm)
        verify_packages(output)
        # Export just declared package inputs. No solution or reference model exists at dispatch.
        project = root / "export/Export.csproj"
        project.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net10.0</TargetFramework>'
                           '<OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings></PropertyGroup>'
                           f'<ItemGroup><PackageReference Include="Cohesive.Semantics" Version="[{version}]" />'
                           '</ItemGroup></Project>')
        shutil.copyfile(ROOT / "PackageSnapshot.cs", project.parent / "Program.cs")
        subprocess.run(["dotnet", "restore", project, "--source", feed, "--source", root / "dependencies",
                        "--packages", root / "cache", "-p:NuGetAudit=false"], check=True)
        subprocess.run(["dotnet", "run", "--no-restore", "--project", project, "--", output / "guides"], check=True)
        shutil.move(output / "guides/packages.json", output / "packages.json")
    for source, name in (("cli", "Cohesive.Sdk.Cli"), ("server", "Cohesive.Adapters.Mcp.Development")):
        shutil.copytree(transfer / source, output / "tools" / name)
    dump(output / "inputs.json", dict(base=BASE, sdk=plan["sdk"], tools=plan["toolRevision"], files=files(output)))


def prepare(repo, output):
    """Create a new immutable input set and record all source revisions and exact file digests."""
    output.mkdir(parents=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source(repo, root / "sdk")
        build(root / "sdk/src", root / "feed", output / "tools")
        (root / "original").mkdir()
        for package in (root / "feed").glob("*.nupkg"):
            baseline(repo, package, root / "original" / package.name)
        for arm, feed in [("baseline", "original"), ("guides", "feed")]:
            restore(root / arm, root / feed)
            shutil.move(root / arm, output / arm)
    verify_packages(output)
    dump(output / "inputs.json", dict(base=BASE, sdk=CATALOG, docs=DOCS, wire=WIRE, files=files(output)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--restart", type=Path, nargs=3, metavar=("FEED", "TRANSFER", "PREVIOUS"))
    args = parser.parse_args()
    if args.restart:
        prepare_restart(args.repo.resolve(), args.output.resolve(), *(path.resolve() for path in args.restart))
    else:
        prepare(args.repo.resolve(), args.output.resolve())
