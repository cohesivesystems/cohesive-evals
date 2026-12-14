"""Build both locked fixtures and a patched diagnostic outside the source tree."""

import shutil
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from string import Template

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import (
    ADAPTER,
    BUILD,
    LEASED,
    QUEUED,
    REGISTRY,
    REQUEST_SCOPE,
)
from cohesive_evals.order_details.fixture import (
    APP,
    BACKGROUND_ORDERS,
    BIN,
    CHUNK_COUNT,
    PROJECT,
    guard_limits,
)
from cohesive_evals.order_details.load import expected_hosts
from cohesive_evals.runtime import capture, run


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


def export_sdk(sdk, revision, dest):
    """Export an exact committed tree, ignoring the checkout's index and local edits."""
    with tempfile.TemporaryFile() as archive:
        run("git", "archive", "--format=tar", revision, cwd=sdk, stdout=archive)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as source:
            source.extractall(dest, filter="data")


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


ASP_NET = "Cohesive.Adapters.AspNet.dll"
CORE = "Cohesive.dll"
OPERATION_FILES = (
    "src/Cohesive/Properties/AssemblyInfo.cs",
    "src/Cohesive/Prelude/OperationContext.cs",
    "src/Cohesive/Prelude/OperationContextAccessors.cs",
    "src/adapters/Cohesive.Adapters.AspNet/OperationContextApplicationBuilderExtensions.cs",
)


def context_services(work, prepared, sdk, revision):
    """Keep the verified services and swap only the ASP.NET adapter on the cloned lease."""
    source = work / "sdk"
    # Hold the entire build graph constant across the integration of SDK main.
    export_sdk(sdk, QUEUED, source)
    middleware = "src/adapters/Cohesive.Adapters.AspNet/OperationContextApplicationBuilderExtensions.cs"
    contents = run(
        "git", "show", f"{revision}:{middleware}", cwd=sdk, capture_output=True
    ).stdout
    (source / middleware).write_bytes(contents)
    project = source / "src/adapters/Cohesive.Adapters.AspNet"
    run("dotnet", "build", project, *BUILD, cwd=source, timeout=300)
    for name in ("native.mjs", "layout.mjs", "fixture.mjs"):
        shutil.copy2(prepared / name, work / name)
    conditions = work / "conditions"
    for label in LEASED:
        shutil.copytree(prepared / "conditions" / label / BIN, conditions / label / BIN)
    shutil.copytree(conditions / "leased", conditions / "context")
    target = conditions / "context" / BIN / ASP_NET
    shutil.copy2(project / "bin/Release/net10.0" / ASP_NET, target)
    return sha(target)


def matched_hosts(work, hosts, *, reader, variants):
    """Clone each diagnostic variant from the same build and retain its identity."""
    conditions = work / "conditions"
    selected = {name: hosts[name] for name in ("conventional", reader)}
    for name in variants:
        if name in selected:
            raise ValueError(f"Duplicate profile host {name}")
        shutil.copytree(conditions / reader, conditions / name)
        selected[name] = hosts[reader]
    return selected


@dataclass(frozen=True)
class Builder:
    """Build disposable services from a probe directory and its locked fixtures."""

    app: Path
    conditions: Path

    def build_inputs(self, work, sdk, name):
        """Prepare SDK inputs and provenance before touching service sources."""
        spec = REGISTRY[name].study
        build = REGISTRY[name].build
        if not sdk:
            if name != "locked":
                raise ValueError(f"{name} requires --sdk")
            return None
        if not spec.revision:
            dump(work / "sdk.json", {"experiment": name, **sdk_inputs(sdk)})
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
        if build.prototype:
            patch = self.app / build.prototype
            run("git", "apply", patch, cwd=prototype)
            inputs["prototypePatchSha256"] = sha(patch)
        dump(work / "sdk.json", inputs)
        return prototype

    def stage_files(self, work, spec):
        """Copy each recipe's support files, allowing a child to replace a control."""
        for relative in spec.files:
            source = self.app / relative
            if source.is_dir():
                shutil.copytree(
                    source,
                    work / source.name,
                    ignore=shutil.ignore_patterns("obj", "bin"),
                )
            else:
                shutil.copy2(source, work / source.name)
        if spec.layout:
            (work / "fixture.mjs").write_text(
                f"export const backgroundOrders = {BACKGROUND_ORDERS};\n"
            )
        if spec.tool:
            run("dotnet", "build", work / spec.tool, *BUILD, cwd=work)

    def render_guard(self, work, name):
        """Generate a standalone check from the selected SDK API and fixture limits."""
        exact = guard_limits()["transaction"]
        guard = REGISTRY[name].build.guard
        reader = guard.reader
        template = Template((self.app / "generated/ReadGuard.cs.in").read_text())
        source = template.substitute(
            json="#define JSON_READER" if reader else "",
            chunks="#define CHECK_CHUNKS" if guard.chunks else "",
            query=guard.query,
            reader=reader,
            rows=exact["rows"],
            bytes=exact["bytes"],
            chunk_count=CHUNK_COUNT,
        )
        (work / "ReadGuard.cs").write_text(source)

    def build_service(self, work, name, label, sdk, *, extra_patches=()):
        """Verify the frozen fixture before patching and compiling its selected reader."""
        kind = "conventional" if label == "conventional" else "cohesive"
        folder = work / "conditions" / label
        shutil.copytree(
            self.conditions / kind,
            folder,
            ignore=shutil.ignore_patterns("bin", "obj", "__pycache__"),
        )
        if kind == "cohesive":
            for item in read_json(folder / "dependency-manifest.json")["packages"]:
                if sha(folder / "packages" / item["file"]) != item["sha256"]:
                    raise ValueError(f"Package mismatch {item['file']}")
        build = REGISTRY[name].build
        for patch in (*build.service_patches(label), *extra_patches):
            run("git", "apply", self.app / patch, cwd=folder)
        lookup = build.lookup
        if lookup:
            probe = (self.app / lookup).read_text()
            call = (
                'backend.GetDetails("small")'
                if kind == "conventional"
                else 'backend.DetailsReply("small", default)'
            )
            mapped = (
                "null"
                if kind == "conventional"
                else "((FulfillmentBackend)backend).LookupTables"
            )
            (folder / PROJECT.parent / "LookupProbe.cs").write_text(
                probe.replace("@LOOKUP@", call).replace("@MAPPED@", mapped)
            )
        if sdk and kind == "cohesive":
            link_sdk(folder, sdk)
            # Building the solution can silently switch external dependencies to Debug.
            run("dotnet", "build", PROJECT, *BUILD, cwd=folder, timeout=300)
        else:
            run("dotnet", "restore", "--locked-mode", "-p:NuGetAudit=false", cwd=folder)
            run("dotnet", "build", "--no-restore", *BUILD, cwd=folder)

    def scope_services(self, work, prepared, sdk, patch, *, copies=("accessor",)):
        """Install just the opted-in entry point and ASP.NET adapter over the verified lease."""
        source = work / "sdk"
        export_sdk(sdk, REQUEST_SCOPE, source)
        self.build_service(work, "rebind", "scoped", source, extra_patches=(patch,))
        for name in ("native.mjs", "layout.mjs", "fixture.mjs"):
            shutil.copy2(prepared / name, work / name)
        conditions = work / "conditions"
        for label in ("conventional", "rebound"):
            shutil.copytree(
                prepared / "conditions" / label / BIN, conditions / label / BIN
            )
        # The same service runs both treatments. The registration patch changes
        # startup only. Preserve the original provider and application dependencies.
        selected = conditions / "scoped" / BIN
        control = conditions / "rebound" / BIN
        changes = {name: sha(selected / name) for name in (ASP_NET, APP)}
        for file in control.glob("*.dll"):
            if file.name not in changes:
                shutil.copy2(file, selected / file.name)
        for name in (
            PROJECT.with_suffix(".runtimeconfig.json").name,
            PROJECT.with_suffix(".deps.json").name,
        ):
            if sha(control / name) != sha(selected / name):
                raise ValueError(f"Changed request host runtime inputs: {name}")
        for label in copies:
            shutil.copytree(selected, conditions / label / BIN)
        return changes

    def principal_services(self, work, prepared, sdk, patch, revisions):
        """Rebuild only the two operation assemblies on a constant SDK graph."""
        self.scope_services(work, prepared, sdk, patch, copies=())
        source = work / "sdk"
        project = source / "src/adapters/Cohesive.Adapters.AspNet"
        conditions = work / "conditions"
        baseline = conditions / "scoped" / BIN
        files = {}
        for label, revision in revisions.items():
            target = conditions / label / BIN
            if label != "scoped":
                shutil.copytree(baseline, target)
                for path in OPERATION_FILES:
                    content = run(
                        "git",
                        "show",
                        f"{revision}:{path}",
                        cwd=sdk,
                        capture_output=True,
                    ).stdout
                    (source / path).write_bytes(content)
                run("dotnet", "build", project, *BUILD, cwd=source, timeout=300)
            for name in (CORE, ASP_NET):
                shutil.copy2(project / "bin/Release/net10.0" / name, target / name)
            files[label] = {name: sha(target / name) for name in (APP, CORE, ASP_NET)}
        return files

    def heartbeat_services(self, work, prepared, overlay, study):
        """Add the same timing hooks to both applications, retaining pinned dependencies."""
        apps = {}
        # Compile the entry point once per application and then swap the
        # verified operation DLLs. Label order cannot affect the selected control.
        (control,) = set(study.labels) - {"conventional", study.candidate}
        for label in ("conventional", control, study.candidate):
            service = work / "conditions" / label
            if label == study.candidate:
                shutil.copytree(prepared / "conditions" / label / BIN, service / BIN)
                shutil.copy2(
                    work / "conditions" / control / BIN / APP, service / BIN / APP
                )
            else:
                self.build_service(
                    work,
                    "rebind",
                    label,
                    prepared / "sdk",
                    extra_patches=("allocation/principal/registration.patch",)
                    if label == control
                    else (),
                )
                folder = service / PROJECT.parent
                for patch in ("queue.patch", "ingress.patch"):
                    run("git", "apply", self.app / "dispatch" / patch, cwd=folder)
                run("git", "apply", overlay / "server.patch", cwd=folder)
                shutil.copy2(self.app / "dispatch/Ingress.cs.in", folder / "Ingress.cs")
                shutil.copy2(overlay / "Heartbeat.cs.in", folder / "Heartbeat.cs")
                run("dotnet", "build", PROJECT, *BUILD, cwd=service, timeout=300)
                # Keep every dependency at its uninstrumented hash.
                for file in (prepared / "conditions" / label / BIN).glob("*.dll"):
                    if file.name != APP:
                        shutil.copy2(file, service / BIN / file.name)
            apps[label] = sha(service / BIN / APP)
        return apps

    def adapters(self, work, sdk, spec, *, instrument=None):
        """Swap only the PostgreSQL DLL. Diagnostic hosts can instrument the exported control too."""
        copy = work / "adapter-source"
        study = spec.study
        if study.baseline and study.same_adapter:
            if study.revision != study.baseline:
                raise ValueError("A shared adapter requires the same SDK revision")
            manifest = {
                label: {
                    **reader,
                    "adapterSha256": sha(work / "conditions" / label / BIN / ADAPTER),
                }
                for label, reader in study.readers.items()
            }
            dump(work / "readers.json", manifest)
            return
        if study.baseline:
            export_sdk(sdk, study.baseline, copy)
            if instrument is not None:
                instrument(copy, revision=study.baseline)
            _, control, candidate = study.labels
            variants = ((candidate, study.revision, ""), (control, study.baseline, ""))
            manifest = "readers.json"
        else:
            variants = spec.build.variants.steps
            manifest = spec.build.variants.manifest
            copy_sdk(sdk, copy)
        project = copy / "src/adapters/Cohesive.Adapters.Postgres"
        data = {}
        for label, version, patch in variants:
            target = work / "conditions" / label / BIN / ADAPTER
            if label != study.labels[-1]:
                if patch:
                    flags = ["--reverse"] if patch.startswith("-") else []
                    run("git", "apply", *flags, self.app / patch.lstrip("-"), cwd=copy)
                run(
                    "dotnet",
                    "build",
                    project / ADAPTER.replace(".dll", ".csproj"),
                    *BUILD,
                    cwd=copy,
                    timeout=300,
                )
                shutil.copy2(project / "bin/Release/net10.0" / ADAPTER, target)
            field = "revision" if study.baseline else "version"
            data[label] = {field: version, "adapterSha256": sha(target)}
        dump(work / manifest, data)

    def build_profile(
        self,
        work,
        sdk,
        *,
        source_dir,
        study,
        baseline,
        reader,
        variants,
        pool_patch=None,
    ):
        """Add measurement points in clean exports and clone one SDK host for a matched control."""
        tail = self.app / "tail"

        source = self.build_inputs(work, sdk, study)
        self.stage_files(work, REGISTRY[study].build)
        adapter = source / "src/adapters/Cohesive.Adapters.Postgres"
        run("git", "apply", tail / "sdk.patch", cwd=adapter)
        shutil.copy2(source_dir / "TailTiming.cs.in", adapter / "TailTiming.cs")
        hosts = expected_hosts(baseline, study)
        for label in ("conventional", reader):
            self.build_service(work, study, label, source)
            service = work / "conditions" / label
            project = service / PROJECT
            run("git", "apply", source_dir / "program.patch", cwd=project.parent)
            if pool_patch:
                run("git", "apply", pool_patch, cwd=project.parent)
            if label == "conventional":
                run("git", "apply", tail / "control.patch", cwd=project.parent)
                shutil.copy2(
                    source_dir / "TailTiming.cs.in", project.parent / "TailTiming.cs"
                )
            run(
                "dotnet",
                "build",
                project,
                "--no-restore",
                *BUILD,
                cwd=service,
                timeout=300,
            )
            hosts[label]["binaries"] = {
                f.name: sha(f) for f in sorted((service / BIN).glob("*.dll"))
            }
        return matched_hosts(work, hosts, reader=reader, variants=variants)

    def prepare(self, work, sdk=None, experiment=None):
        """Build one registered comparison in a fresh directory outside this checkout."""
        name = experiment or ("generated" if sdk else "locked")
        spec = REGISTRY[name]
        if experiment and not spec.selectable:
            raise ValueError(f"{name} is not a selectable experiment")
        work.mkdir()
        source = self.build_inputs(work, sdk, name)
        self.stage_files(work, spec.build)
        if source:
            self.render_guard(work, name)
        candidate = spec.study.labels[-1]
        builds = ("conventional", candidate, *dict(spec.build.controls))
        for label in builds:
            self.build_service(work, name, label, source)

        conditions = work / "conditions"
        for label in spec.study.labels:
            if label not in builds:
                shutil.copytree(conditions / candidate, conditions / label)
        if spec.build.variants or spec.study.baseline:
            self.adapters(work, sdk, spec)
