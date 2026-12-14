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


def baseline(repo, package, destination):
    """Keep every non-Markdown payload unchanged and restore pre-audit package help."""
    name = package.name.removesuffix(f".{VERSION}.nupkg")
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


def restore(folder, feed):
    """Resolve a fresh package graph, then retain its lock and only locked offline dependencies."""
    folder.mkdir()
    project = folder / "Fulfillment.csproj"
    refs = [f'    <PackageReference Include="{name}" Version="[{VERSION}]" />' for name in DIRECT]
    project.write_text((ROOT / "project.xml").read_text().replace("<!-- dependencies -->", "\n".join(refs)))
    cache = folder.parent / (folder.name + "-cache")
    subprocess.run(["dotnet", "restore", project, "--source", feed, "--source", "https://api.nuget.org/v3/index.json",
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
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.output.resolve())
