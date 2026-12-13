"""Build both locked fixtures and a patched diagnostic outside the source tree."""

import argparse
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent


def local_project(
    folder,
    label,
    sdk,
    streaming,
    web_json=False,
    factor=False,
    keyed=False,
    provider=False,
    flatten=False,
    hot=False,
):
    """Replace fixture package references in a disposable copy and force the chosen reader."""
    project = folder / "src/Fulfillment.Application/Fulfillment.Application.csproj"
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
    if streaming and label in ("stream", "direct"):
        run("git", "apply", HERE / "streaming/stream.patch", cwd=folder)
        if label == "direct":
            run("git", "apply", HERE / "streaming/fuse.patch", cwd=folder)
    else:
        patch = "compiled.patch" if streaming or label == "direct" else "generic.patch"
        run("git", "apply", HERE / "generated" / patch, cwd=folder)
    if web_json:
        run("git", "apply", HERE / "json/writer.patch", cwd=folder)
    if provider:
        patch = "flatten/flatten.patch" if flatten else "provider/provider.patch"
        run("git", "apply", HERE / ("hot/reader.patch" if hot else patch), cwd=folder)
    elif factor:
        patch = "keyed/keyed.patch" if keyed else "factor/factor.patch"
        run("git", "apply", HERE / patch, cwd=folder)
    # Building the solution can silently switch out-of-tree dependencies to Debug.
    run(
        "dotnet",
        "build",
        project,
        "-c",
        "Release",
        "-p:NuGetAudit=false",
        "-m:1",
        "-nr:false",
        "-p:UseSharedCompilation=false",
        cwd=folder,
    )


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


def adapter_variants(work, sdk, sql, lowering, hot=False):
    """Compile controls outside the SDK checkout and swap only the adapter DLL."""
    copy = work / "adapter-source"
    copy_sdk(sdk, copy)
    if hot:
        # Both prepared-reader experiments compare to the original tuple sort.
        run("git", "apply", "--reverse", HERE / "order/fusion.patch", cwd=copy)
    project = copy / "src/adapters/Cohesive.Adapters.Postgres"
    dll = Path("bin/Release/net10.0/Cohesive.Adapters.Postgres.dll")
    data = {}
    versions = (
        (("direct", "folded"), ("cohesive", "baseline"))
        if sql
        else (
            ("direct", "positional"),
            ("stream", "cached"),
            ("cohesive", "baseline"),
        )
    )
    if lowering:
        versions = (
            ("direct", "both"),
            ("equality", "equality"),
            ("prior", "prior"),
            ("limit", "limit"),
        )
    if hot:
        versions = (("direct", "fused"), ("decode", "baseline"))
    for label, version in versions:
        target = work / "conditions" / label / "src/Fulfillment.Application" / dll
        if label != "direct":
            if lowering:
                # The scratch tree starts with both changes. Undo the bound, then
                # equality, then reapply the bound to obtain all four combinations.
                patch = "nullsafe" if label == "prior" else "parameter"
                flags = ["--reverse"] if label == "limit" else []
                run(
                    "git",
                    "apply",
                    *flags,
                    HERE / "lowering" / f"{patch}.patch",
                    cwd=copy,
                )
            elif not hot:
                run(
                    "git",
                    "apply",
                    HERE / ("sql" if sql else "fixed-cost") / f"{version}.patch",
                    cwd=copy,
                )
            run(
                "dotnet",
                "build",
                project / "Cohesive.Adapters.Postgres.csproj",
                "-c",
                "Release",
                "-p:NuGetAudit=false",
                "-m:1",
                "-nr:false",
                "-p:UseSharedCompilation=false",
                cwd=copy,
                timeout=300,
            )
            shutil.copy2(project / dll, target)
        data[label] = {"version": version, "adapterSha256": sha(target)}
    if hot:
        dump(work / "readers.json", data)
        return
    if lowering:
        dump(work / "lowering.json", data)
        shutil.copy2(HERE / "lowering/compare.py", work / "compare.py")
        return
    if sql:
        dump(work / "sql-variants.json", data)
        shutil.copy2(HERE / "sql/plans.py", work / "plans.py")
        return
    dump(work / "variants.json", data)
    shutil.copy2(HERE / "fixed-cost/stages.patch", work / "stages.patch")


def prepare(
    work,
    sdk=None,
    streaming=False,
    commands=False,
    sql=False,
    indexes=False,
    lowering=False,
    web_json=False,
    profile=False,
    factor=False,
    keyed=False,
    provider=False,
    flatten=False,
    hot=False,
    order=False,
    partition=False,
):
    """Use fresh scratch copies, checking pinned package hashes before compiling."""
    if work.is_relative_to(HERE.parents[3]):
        raise ValueError(
            "Select a fresh working directory outside the evaluation checkout"
        )
    experiments = (
        sql,
        commands,
        indexes,
        lowering,
        web_json,
        profile,
        factor,
        keyed,
        provider,
        flatten,
        hot,
        order,
        partition,
    )
    if sum(experiments) > 1:
        raise ValueError("Choose one adapter experiment")
    hot = hot or order or partition
    provider = provider or flatten or hot
    factor = factor or keyed or provider
    profile = profile or factor
    web_json = web_json or profile
    indexes = indexes or lowering or web_json
    streaming = streaming or commands or sql or indexes
    if streaming and not sdk:
        raise ValueError("--streaming requires a local --sdk")
    work.mkdir()
    if sdk:
        inputs = sdk_inputs(sdk)
        if hot:
            # Apply experimental readers only to a disposable SDK copy.
            prototype = work / "prototype"
            copy_sdk(sdk, prototype)
            if partition:
                inputs["experiment"] = "partition"
                inputs["schemaPatchSha256"] = sha(HERE / "partition/schema.patch")
                inputs["planPatchSha256"] = sha(HERE / "partition/plan.patch")
            elif order:
                inputs["experiment"] = "order"
                shutil.copy2(
                    HERE / "order/compare_finish.py", work / "compare_finish.py"
                )
                shutil.copytree(
                    HERE / "order/Finish",
                    work / "Finish",
                    ignore=shutil.ignore_patterns("obj", "bin"),
                )
            else:
                # Replay the decoder experiment on the same pre-ordering sources.
                run(
                    "git",
                    "apply",
                    "--reverse",
                    HERE / "order/fusion.patch",
                    cwd=prototype,
                )
                patch = HERE / "hot/fusion.patch"
                run("git", "apply", patch, cwd=prototype)
                inputs["prototypePatchSha256"] = sha(patch)
            inputs["orderingPatchSha256"] = sha(HERE / "order/fusion.patch")
        dump(work / "sdk.json", inputs)
        for name in ("guard.py", "guard.patch"):
            shutil.copy2(HERE / "generated" / name, work / name)
        if streaming:
            for name in ("allocations.py", "allocations.patch"):
                shutil.copy2(HERE / "streaming" / name, work / name)
            patch = work / "guard.patch"
            patch.write_text(
                patch.read_text()
                .replace(
                    "persistence.Query(", "persistence.QueryWithStreamingProjection("
                )
                .replace("HasCompiledProjection", "UsesStreamingProjection")
                .replace("Projection unavailable", "Streaming unavailable")
            )
    source = HERE.parents[1] / "conditions"
    conditions = work / "conditions"
    labels = ("conventional", "cohesive", "direct")
    for label in (*labels, "stream") if streaming else labels:
        folder = conditions / label
        if (commands or sql or indexes) and label in ("cohesive", "stream"):
            continue
        fixture = source / ("conventional" if label == "conventional" else "cohesive")
        shutil.copytree(
            fixture, folder, ignore=shutil.ignore_patterns("bin", "obj", "__pycache__")
        )
        if label != "conventional":
            for item in read_json(folder / "dependency-manifest.json")["packages"]:
                if sha(folder / "packages" / item["file"]) != item["sha256"]:
                    raise ValueError(f"Package mismatch {item['file']}")
        if indexes:
            run("git", "apply", HERE / "indexes" / f"{label}.patch", cwd=folder)
        if profile:
            run("git", "apply", HERE / "cpu/counter.patch", cwd=folder)
        if hot:
            run("git", "apply", HERE / "hot/prepared.patch", cwd=folder)
        if partition:
            run("git", "apply", HERE / "partition/plan.patch", cwd=folder)
            if label == "direct":
                run("git", "apply", HERE / "partition/schema.patch", cwd=folder)
        if sdk and label != "conventional":
            local_project(
                folder,
                label,
                prototype if hot else sdk,
                streaming,
                web_json,
                factor,
                keyed,
                provider,
                flatten,
                hot,
            )
            continue
        if label == "direct":
            run("git", "apply", HERE / "direct.patch", cwd=folder)
        run("dotnet", "restore", "--locked-mode", "-p:NuGetAudit=false", cwd=folder)
        run(
            "dotnet",
            "build",
            "--no-restore",
            "-c",
            "Release",
            "-m:1",
            "-nr:false",
            "-p:UseSharedCompilation=false",
            cwd=folder,
        )
    if indexes:
        for name in ("layout.mjs", "measure.py", "diagnose.py"):
            shutil.copy2(HERE / "indexes" / name, work / name)
        shutil.copy2(HERE / "sql/plans.py", work / "plans.py")
    if web_json:
        # Exercise the JSON delegate itself under finite provider budgets.
        guard = work / "guard.patch"
        guard.write_text(
            guard.read_text()
            .replace('.ReadAsync("small")', '.PrepareWebJson()("small", default)')
            .replace(
                '+            Console.WriteLine("Checked compiled transaction, rows and bytes");',
                '+            if (await exact.PrepareWebJson()("small", default) is not { ChildCount: 8 }) throw new InvalidOperationException("JSON admission failed");\n+            Console.WriteLine("Checked compiled transaction, rows and bytes");',
            )
            .replace("@@ -54,6 +54,37 @@", "@@ -54,6 +54,38 @@")
        )
        variant, marker = ("cohesive", "dto-control")
        if provider:
            variant, marker = "decode", "decode-control"
            shutil.copy2(HERE / "provider/sample.py", work / "sample.py")
            for name in ("study_cover.py", "covering.mjs"):
                shutil.copy2(HERE / "covering" / name, work / name)
        elif keyed:
            variant, marker = "grouped", "grouped-control"
        control = conditions / variant
        shutil.copytree(conditions / "direct", control)
        (control / "src/Fulfillment.Application/bin/Release/net10.0" / marker).touch()
        shutil.copy2(HERE / "json/compare_json.py", work / "compare_json.py")
        shutil.copy2(HERE / "json/allocations.patch", work / "allocations.patch")
    if factor:
        if not provider:
            flat = conditions / "flat"
            shutil.copytree(conditions / "direct", flat)
            (
                flat / "src/Fulfillment.Application/bin/Release/net10.0/flat-control"
            ).touch()
        for name in ("compare_factor.py", "factor_plans.py", "wire.mjs"):
            shutil.copy2(HERE / "factor" / name, work / name)
        guard.write_text(
            guard.read_text()
            .replace("PrepareWebJson()", "PrepareWebJson(factorParent: true)")
            .replace("query, 7, 344", "query, 7, long.MaxValue")
            .replace("@@ -54,6 +54,38 @@", "@@ -54,6 +54,39 @@")
            .replace(
                '+            Console.WriteLine("Checked compiled transaction, rows and bytes");',
                '+            if (await details.PrepareWebJson(factorParent: true)("chunks", default) is not { ChildCount: 1025 }) throw new InvalidOperationException("Lost child at chunk boundary");\n+            Console.WriteLine("Checked compiled transaction, rows and bytes");',
            )
        )
        if provider:
            guard.write_text(
                guard.read_text().replace(
                    "PrepareWebJson(factorParent: true)",
                    "PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true)",
                )
            )
        if flatten:
            guard.write_text(
                guard.read_text().replace(
                    "inferPresence: true)", "inferPresence: true, flattenJoins: true)"
                )
            )
            (work / "flatten").touch()
            shutil.copy2(HERE / "flatten/compare_rounds.py", work / "compare_rounds.py")
        if keyed:
            decode = conditions / "decode"
            shutil.copytree(conditions / "direct", decode)
            (
                decode
                / "src/Fulfillment.Application/bin/Release/net10.0/decode-control"
            ).touch()
            guard.write_text(
                guard.read_text().replace(
                    "PrepareWebJson(factorParent: true)", "PrepareKeyedWebJson()"
                )
            )
    if profile:
        shutil.copytree(
            HERE / "cpu/Stacks",
            work / "Stacks",
            ignore=shutil.ignore_patterns("bin", "obj"),
        )
        for name in (
            "profile_readers.py",
            "native.mjs",
            "parent_cost.py",
            "recheck.patch",
            "summary_cpu.py",
        ):
            shutil.copy2(HERE / "cpu" / name, work / name)
        run(
            "dotnet",
            "build",
            work / "Stacks",
            "-c",
            "Release",
            "-p:NuGetAudit=false",
            cwd=work,
        )
    if partition:
        # The existing decode-control marker selects the unmodified schema.
        # Neither reader reverses compact ordering in this experiment.
        dll = Path("src/Fulfillment.Application/bin/Release/net10.0") / "Cohesive.Adapters.Postgres.dll"
        dump(
            work / "readers.json",
            {
                label: {
                    "partitionCollation": collation,
                    "adapterSha256": sha(conditions / label / dll),
                }
                for label, collation in (("decode", "default"), ("direct", "C"))
            },
        )
    elif hot:
        adapter_variants(work, sdk, sql, lowering, hot=True)
    if hot:
        shutil.copy2(HERE / "hot/compare_hot.py", work / "compare_hot.py")
        shutil.copy2(HERE / "flatten/compare_rounds.py", work / "compare_rounds.py")
    if commands or sql or lowering:
        controls = (
            ("equality", "prior", "limit")
            if lowering
            else (("cohesive",) if sql else ("cohesive", "stream"))
        )
        for label in controls:
            shutil.copytree(conditions / "direct", conditions / label)
        adapter_variants(work, sdk, sql, lowering)
    for name in (
        "postgres.mjs",
        "probe.py",
        "runprobe.py",
        "limits.py",
        "summarize.py",
    ):
        shutil.copy2(HERE / name, work / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--sdk",
        type=Path,
        help="Compare generic and compiled projections from one local SDK checkout",
    )
    parser.add_argument(
        "--streaming",
        action="store_true",
        help="Compare buffered, streaming and fused response DTOs",
    )
    parser.add_argument(
        "--commands",
        action="store_true",
        help="Compare adapter command construction on identical fused service binaries",
    )
    parser.add_argument(
        "--sql",
        action="store_true",
        help="Compare terminal SQL projection folding on fused services",
    )
    parser.add_argument(
        "--indexes",
        action="store_true",
        help="Build the conventional and fused readers with matching order indexes",
    )
    parser.add_argument(
        "--lowering",
        action="store_true",
        help="Compare equality and fixed limits on the indexed fixture",
    )
    parser.add_argument(
        "--web-json",
        action="store_true",
        help="Compare the indexed DTO and direct Web JSON readers",
    )
    parser.add_argument(
        "--profile",
        action="store_true",
        help="Build Web JSON comparisons with CPU counters and EventPipe profiling",
    )
    parser.add_argument(
        "--factor",
        action="store_true",
        help="Compare flat and factored Web JSON with CPU counters",
    )
    parser.add_argument(
        "--keyed",
        action="store_true",
        help="Compare streaming a proven singleton parent against flat and grouped JSON",
    )
    parser.add_argument(
        "--provider",
        action="store_true",
        help="Measure inferred PostgreSQL presence markers against keyed decoding",
    )
    parser.add_argument(
        "--flatten",
        action="store_true",
        help="Compare direct joins against inferred-presence subqueries",
    )
    parser.add_argument(
        "--hot",
        action="store_true",
        help="Compare fused child decoding with the prior prepared reader",
    )
    parser.add_argument(
        "--order",
        action="store_true",
        help="Compare projected ordinal keys against full tuple sorting",
    )
    parser.add_argument(
        "--partition",
        action="store_true",
        help="Compare default and C partition collations with identical compact readers",
    )
    args = parser.parse_args()
    prepare(
        args.work.resolve(),
        args.sdk.resolve() if args.sdk else None,
        args.streaming,
        args.commands,
        args.sql,
        args.indexes,
        args.lowering,
        args.web_json,
        args.profile,
        args.factor,
        args.keyed,
        args.provider,
        args.flatten,
        args.hot,
        args.order,
        args.partition,
    )
