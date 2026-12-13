"""Build both locked fixtures and a patched diagnostic outside the source tree."""

import argparse
import shutil
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import (
    REGISTRY,
    inherited,
    lineage,
    service_patches,
)
from cohesive_evals.order_details.fixture import (
    BACKGROUND_ORDERS,
    CHUNK_COUNT,
    guard_limits,
)
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent


def sdk_inputs(sdk):
    """Identify the development revision and changed source files, including new files."""

    def git(*args):
        """Read revision and working-tree identifiers from the SDK checkout."""
        return capture("git", "-c", "core.fsmonitor=false", *args, cwd=sdk)

    names = set(git("diff", "--name-only", "HEAD", "--", "src").splitlines())
    names.update(
        git("ls-files", "--others", "--exclude-standard", "--", "src").splitlines()
    )
    return {
        "revision": git("rev-parse", "HEAD"),
        "changes": {
            name: sha(sdk / name) if (sdk / name).is_file() else None
            for name in sorted(names)
        },
    }


def copy_sdk(sdk, copy):
    """Copy current SDK sources without build products for isolated adapter changes."""
    names = capture(
        "git",
        "-c",
        "core.fsmonitor=false",
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        cwd=sdk,
    )
    for name in names.rstrip("\0").split("\0"):
        if (sdk / name).is_file():
            (copy / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(sdk / name, copy / name)


PROJECT = Path("src/Fulfillment.Application/Fulfillment.Application.csproj")
BIN = PROJECT.parent / "bin/Release/net10.0"
ADAPTER = "Cohesive.Adapters.Postgres.dll"
BUILD = (
    "-c",
    "Release",
    "-m:1",
    "-nr:false",
    "-p:UseSharedCompilation=false",
    "-p:NuGetAudit=false",
)


def export_sdk(sdk, revision, dest):
    """Export an exact committed tree, ignoring the checkout's index and local edits."""
    with tempfile.TemporaryFile() as archive:
        run("git", "archive", "--format=tar", revision, cwd=sdk, stdout=archive)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as source:
            source.extractall(dest, filter="data")


def build_inputs(work, sdk, name):
    """Prepare SDK inputs and provenance before touching service sources."""
    spec = REGISTRY[name]
    if not sdk:
        if name != "locked":
            raise ValueError(f"{name} requires --sdk")
        return None
    if not spec.revision:
        dump(work / "sdk.json", sdk_inputs(sdk))
        return sdk
    prototype = work / "prototype"
    export_sdk(sdk, spec.revision, prototype)
    inputs = {
        "experiment": name,
        "revision": spec.revision,
        "baseline": spec.baseline,
        "labels": spec.labels,
        "changes": {},
    }
    if spec.prototype:
        patch = HERE / spec.prototype
        run("git", "apply", patch, cwd=prototype)
        inputs["prototypePatchSha256"] = sha(patch)
    dump(work / "sdk.json", inputs)
    return prototype


def stage_files(work, steps):
    """Copy each recipe's support files, allowing a child to replace a control."""
    for step in steps:
        for relative in REGISTRY[step].files:
            source = HERE / relative
            if source.is_dir():
                shutil.copytree(
                    source,
                    work / source.name,
                    ignore=shutil.ignore_patterns("obj", "bin"),
                )
            else:
                shutil.copy2(source, work / source.name)
    if "indexes" in steps:
        (work / "fixture.mjs").write_text(
            f"export const backgroundOrders = {BACKGROUND_ORDERS};\n"
        )
    if "profile" in steps:
        run("dotnet", "build", work / "Stacks", *BUILD, cwd=work)
    if "flatten" in steps:
        (work / "flatten").touch()


def render_guard(work, name, steps):
    """Bind independently computed row and byte limits to the scratch guard."""
    limits = guard_limits()
    exact = limits["transaction"]
    low = limits["rejectedLimits"]
    guard = work / "guard.patch"
    text = guard.read_text()
    if "streaming" in steps:
        text = (
            text.replace(
                "persistence.Query(", "persistence.QueryWithStreamingProjection("
            )
            .replace("HasCompiledProjection", "UsesStreamingProjection")
            .replace("Projection unavailable", "Streaming unavailable")
        )
    method = inherited(name, "guard")
    checks = []
    if method:
        checks.append(
            f'+            if (await exact.{method}("small", default) is not {{ ChildCount: {exact["rows"]} }}) throw new InvalidOperationException("JSON admission failed");'
        )
    if "factor" in steps:
        checks.append(
            f'+            if (await details.{method}("chunks", default) is not {{ ChildCount: {CHUNK_COUNT} }}) throw new InvalidOperationException("Lost child at chunk boundary");'
        )
    tokens = {
        "ROWS": exact["rows"],
        "BYTES": exact["bytes"],
        "LOW_ROWS": low["rows"],
        "LOW_BYTES": low["bytes"],
        "ROW_BUDGET": "long.MaxValue" if "factor" in steps else exact["bytes"],
        "READ": f'.{method}("small", default)' if method else '.ReadAsync("small")',
    }
    text = text.replace("+@JSON_CHECKS@\n", "".join(line + "\n" for line in checks))
    for key, value in tokens.items():
        text = text.replace(f"@{key}@", str(value))
    guard.write_text(text)


def link_sdk(folder, sdk):
    """Replace package references only in a disposable Cohesive app project."""
    project = folder / PROJECT
    tree = ET.parse(project)
    for item in tree.iter("PackageReference"):
        name = item.get("Include")
        if name.startswith("Cohesive."):
            base = sdk / "src"
            if name.startswith("Cohesive.Adapters."):
                base /= "adapters"
            item.tag = "ProjectReference"
            item.attrib.pop("Version")
            item.set("Include", str(base / name / f"{name}.csproj"))
    tree.write(project)


def build_service(work, name, label, sdk):
    """Verify the frozen fixture before patching and compiling its selected reader."""
    kind = "conventional" if label == "conventional" else "cohesive"
    folder = work / "conditions" / label
    shutil.copytree(
        HERE.parents[1] / "conditions" / kind,
        folder,
        ignore=shutil.ignore_patterns("bin", "obj", "__pycache__"),
    )
    if kind == "cohesive":
        for item in read_json(folder / "dependency-manifest.json")["packages"]:
            if sha(folder / "packages" / item["file"]) != item["sha256"]:
                raise ValueError(f"Package mismatch {item['file']}")
    for patch in service_patches(name, label):
        run("git", "apply", HERE / patch, cwd=folder)
    if "prepared" in lineage(name):
        probe = (HERE / "hot/LookupProbe.cs.in").read_text()
        call = (
            'backend.GetDetails("small")'
            if kind == "conventional"
            else 'backend.DetailsReply("small", default)'
        )
        (folder / PROJECT.parent / "LookupProbe.cs").write_text(
            probe.replace("@LOOKUP@", call)
        )
    if sdk and kind == "cohesive":
        link_sdk(folder, sdk)
        # Building the solution can silently switch external dependencies to Debug.
        run("dotnet", "build", PROJECT, *BUILD, cwd=folder, timeout=300)
    else:
        run("dotnet", "restore", "--locked-mode", "-p:NuGetAudit=false", cwd=folder)
        run("dotnet", "build", "--no-restore", *BUILD, cwd=folder)


def adapters(work, sdk, spec):
    """Swap only the PostgreSQL DLL in cloned services and record each variant."""
    copy = work / "adapter-source"
    variants = spec.variants
    manifest = spec.manifest
    if spec.baseline:
        export_sdk(sdk, spec.baseline, copy)
        _, control, candidate = spec.labels
        variants = ((candidate, spec.revision, ""), (control, spec.baseline, ""))
        manifest = "readers.json"
    else:
        copy_sdk(sdk, copy)
    project = copy / "src/adapters/Cohesive.Adapters.Postgres"
    data = {}
    for label, version, patch in variants:
        target = work / "conditions" / label / BIN / ADAPTER
        if label != spec.labels[-1]:
            if patch:
                flags = ["--reverse"] if patch.startswith("-") else []
                run("git", "apply", *flags, HERE / patch.lstrip("-"), cwd=copy)
            run(
                "dotnet",
                "build",
                project / ADAPTER.replace(".dll", ".csproj"),
                *BUILD,
                cwd=copy,
                timeout=300,
            )
            shutil.copy2(project / "bin/Release/net10.0" / ADAPTER, target)
        field = "revision" if spec.baseline else "version"
        data[label] = {field: version, "adapterSha256": sha(target)}
    dump(work / manifest, data)


def prepare(work, sdk=None, experiment=None):
    """Build one registered comparison in a fresh directory outside this checkout."""
    if work.is_relative_to(HERE.parents[3]):
        raise ValueError("Select a working directory outside the evaluation checkout")
    name = experiment or ("generated" if sdk else "locked")
    spec = REGISTRY[name]
    steps = lineage(name)
    work.mkdir()
    source = build_inputs(work, sdk, name)
    stage_files(work, steps)
    if source:
        render_guard(work, name, steps)
    candidate = spec.labels[-1]
    for label in ("conventional", candidate, *dict(spec.builds)):
        build_service(work, name, label, source)

    conditions = work / "conditions"
    controls = inherited(name, "controls") or ()
    markers = {
        "cohesive": "dto-control",
        "flat": "flat-control",
        "decode": "decode-control",
        "grouped": "grouped-control",
    }
    copies = [label for label, _, _ in spec.variants if label != candidate]
    if spec.baseline:
        copies.append(spec.labels[1])
    for label in (*controls, *copies):
        shutil.copytree(conditions / candidate, conditions / label)
        if label in controls:
            (conditions / label / BIN / markers[label]).touch()
    if spec.variants or spec.baseline:
        adapters(work, sdk, spec)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--sdk", type=Path)
    experiments = parser.add_mutually_exclusive_group()
    for name in REGISTRY:
        if name not in ("locked", "generated", "prepared"):
            experiments.add_argument(
                "--" + name, dest="experiment", action="store_const", const=name
            )
    args = parser.parse_args()
    prepare(
        args.work.resolve(), args.sdk.resolve() if args.sdk else None, args.experiment
    )
