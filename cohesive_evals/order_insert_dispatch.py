"""Separate synchronous PostgreSQL insert dispatch from asynchronous completion."""

import argparse
import shutil
import tarfile
from pathlib import Path
from statistics import median
from typing import NamedTuple

from cohesive_evals import order_handoff as gate
from cohesive_evals import order_inserts as inserts
from cohesive_evals import order_placement as placement
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import run

ADAPTER = inserts.ADAPTER._replace(
    baseline=inserts.ADAPTER.candidate,
    candidate="689b199c75dccd39d2fc895e443f9e8820cde4d5",
)
NPGSQL = "d3768398c17877b3a916c3c4d87e8e11698991fc"
ARCHIVE = "3d482dbcd2c90f64c287de1e8f39a8b110216c279e1e8ec229e948367deb79a2"
PROVIDER = "Npgsql.dll"
MODES = (
    "sdk",
    "fresh",
    "nonnullable",
    "boxed",
    "short",
    "three",
    "uncancelled",
    "csharp",
)
CLOCKS = ("Entry", "Bind", "Sql", "Prepare", "BeforeWrite", "Encode", "Flush", "Reader")


class Profile(NamedTuple):
    """One balanced schedule, pinned SDK export and optional provider instrumentation."""

    revision: str
    modes: tuple[str, ...]
    layers: tuple[str, ...]
    provider: tuple[str, ...] = ()
    clocks: tuple[str, ...] = ()

    def inputs(self, probe):
        """Return the driver, SDK and provider patch sequences for collection and replay."""
        root = probe / "dispatch"
        return (
            (
                *gate.patches(probe, gate.RUNS[0]),
                *(root / f"{k}.patch" for k in self.layers),
            ),
            tuple(root / f"{k}-sdk.patch" for k in self.layers),
            tuple(root / f"{k}.patch" for k in self.provider),
        )

    def mode(self, index, number, revision):
        """Rotate by stock revision so every variant occupies each position equally."""
        block, pos = divmod(revision, len(self.modes))
        offset = (pos + 1) // 2 if pos % 2 else -(pos // 2)
        return self.modes[(index + number + block + offset) % len(self.modes)]


PROFILES = {
    "profile": Profile(ADAPTER.baseline, MODES, ("dispatch",)),
    "layers": Profile(
        ADAPTER.baseline, MODES, ("dispatch", "clocks"), ("npgsql",), CLOCKS
    ),
    "wire": Profile(
        ADAPTER.baseline,
        ("sdk", "initial", "three", "csharp"),
        ("dispatch", "clocks", "socket"),
        ("npgsql", "socket-provider"),
        (*CLOCKS, "FlushSetup", "Socket"),
    ),
    "final": Profile(ADAPTER.candidate, ("sdk", "csharp"), ("dispatch", "final")),
}


def measurements(span, tick, spec, mode):
    """Reject missing calls, overlapping clocks and changed parameters before reporting µs."""
    initial = mode == "initial" or (
        mode == "sdk" and spec.revision == ADAPTER.candidate
    )
    parameters = 9 if mode in ("three", "csharp") else 14 if initial else 17
    if (
        span["Variant"] != mode
        or span["Parameters"] != parameters
        or span["Cancellable"] != (0 if mode in ("uncancelled", "csharp") else 3)
        or span["Submissions"] != 3
        or span["WriteCalls"] != 4
        or span["Insert"] != sum(span[k] for k in inserts.TABLES)
        or not 0
        < span["Setup"] + span["Writes"]
        <= span["Attempt"]
        <= tick - span["Wait"]
        or span["Writes"] < span["Insert"]
    ):
        raise ValueError("Inconsistent insert dispatch")
    clocks = span.get("Clock", {})
    if set(clocks) != set(spec.clocks) or span.get("Marks", 0) != 3 * len(spec.clocks):
        raise ValueError("Incomplete provider instrumentation")
    values = {
        key: span[key]
        for key in (*inserts.TABLES, "Setup", "Dispatch", "Insert", "Attempt")
    }
    values["AfterDispatch"] = span["Insert"] - span["Dispatch"]
    if clocks:
        values.update(clocks)
        values["Return"] = span["Dispatch"] - sum(clocks.values())
    if any(type(t) is not int or t <= 0 for t in values.values()):
        raise ValueError("Invalid or overlapping dispatch clocks")
    return {k: t / 1000 for k, t in values.items()}


def rounds(data, index, spec, measure=measurements):
    """Group checked transactions by mode within one round, irrespective of arrival order."""
    placement.check_setup(data, index, 1)
    if data["groups"] != 1 or data["reversed"] is not False:
        raise ValueError("Unexpected gate configuration")
    for number, row in enumerate(data["samples"]):
        inserts.checked_batch(row, number, None)
        groups = {mode: [] for mode in spec.modes}
        records = sorted(
            zip(row["spans"], row["ticks"], strict=True), key=lambda r: r[0]["Revision"]
        )
        for revision, (span, tick) in enumerate(records):
            if span["Revision"] != revision:
                raise ValueError("Missing or repeated revision")
            mode = spec.mode(index, number, revision)
            groups[mode].append(measure(span, tick, spec, mode))
        yield {
            mode: {key: median(v[key] for v in observations) for key in observations[0]}
            for mode, observations in groups.items()
        }


def profile(probe, folder, spec, *, measure=measurements, comparisons=(), check=None):
    """Check source and runtime provenance and compute median within-round differences."""
    client, sdk, provider = spec.inputs(probe)
    trials = matrix.verified_trials(
        folder, probe / "matrix", (*client, *sdk, *provider), TRIALS
    )
    reference = read_json(probe / "inserts/handoff/inputs.json")["binaries"][PROVIDER]
    inputs = read_json(folder / "inputs.json")
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    first = trials[TRIALS[0]]
    stock = inputs["binaries"][PROVIDER] == reference
    if (
        inputs["sdk"] != spec.revision
        or stock != (not provider)
        or first["postgresImage"] != runtime["postgres"]
        or first["runtimes"] != runtime["dotnet"]
    ):
        raise ValueError("Changed SDK or provider")
    if check:
        check(inputs, trials)
    samples = [
        r
        for i, name in enumerate(TRIALS)
        for r in rounds(trials[name], i, spec, measure)
    ]
    keys = samples[0]["sdk"]
    contrasts = [("sdk", "csharp"), *comparisons]
    if "fresh" in spec.modes:
        contrasts += [
            ("fresh", "sdk"),
            ("fresh", "nonnullable"),
            ("fresh", "boxed"),
            ("boxed", "short"),
            ("short", "three"),
            ("sdk", "uncancelled"),
        ]
    if "three" in spec.modes:
        contrasts.append(("three", "csharp"))
    if "initial" in spec.modes:
        contrasts += [("sdk", "initial"), ("initial", "csharp")]
    differences = {}
    for left, right in contrasts:
        report = {}
        for k in keys:
            delta = [r[left][k] - r[right][k] for r in samples]
            report[k] = {"median": median(delta), "positive": sum(d > 0 for d in delta)}
        differences[f"{left}Minus{right.title()}"] = report
    return {
        "sdk": spec.revision,
        "providerSource": NPGSQL if provider else None,
        "providerDigest": inputs["binaries"][PROVIDER],
        "rounds": len(samples),
        "orders": len(samples) * matrix.COUNT,
        "medians": {
            mode: {k: median(r[mode][k] for r in samples) for k in keys}
            for mode in spec.modes
        },
        "differences": differences,
    }


def instrument(work, patches, client):
    """Rebuild the exact upstream source for diagnostics only, verifying it before extraction."""
    archive = work / "npgsql.tar.gz"
    if not archive.exists():
        run(
            "curl",
            "-fsSL",
            "--max-time",
            "60",
            "-o",
            archive,
            f"https://codeload.github.com/npgsql/npgsql/tar.gz/{NPGSQL}",
        )
    if sha(archive) != ARCHIVE:
        raise ValueError("Changed Npgsql source archive")
    # Use separate trees so the deeper patch never leaks into the first diagnostic.
    source = work / ("provider-" + patches[-1].stem)
    with tarfile.open(archive) as package:
        package.extractall(source, filter="data")
    root = source / f"npgsql-{NPGSQL}"
    for patch in patches:
        run("git", "apply", patch, cwd=root)
    run(
        "dotnet",
        "build",
        "src/Npgsql/Npgsql.csproj",
        "-c",
        "Release",
        "-f",
        "net10.0",
        "-p:NuGetAudit=false",
        "-p:TreatWarningsAsErrors=false",
        cwd=root,
    )
    shutil.copy2(
        root / "src/Npgsql/bin/Release/net10.0" / PROVIDER, client.parent / PROVIDER
    )


def build_profile(probe, sdk, work, name, spec, *, provider_dll=None):
    """Build the diagnostic once for schedules that must share exact binaries."""
    root = work / name
    root.mkdir()
    export_sdk(sdk, spec.revision, root / "sdk")
    driver, patches, provider = spec.inputs(probe)
    for patch in patches:
        # The final SDK needs just the counters, never the experimental command variants.
        exclude = (
            ("--exclude=**/PostgresLocalTransaction.cs",)
            if "final" in spec.layers and patch == patches[0]
            else ()
        )
        run("git", "apply", *exclude, patch, cwd=root / "sdk")
    dll = build(probe / "matrix", root, patch=driver)
    if provider_dll:
        shutil.copy2(provider_dll, dll.parent / PROVIDER)
    elif provider:
        instrument(work, provider, dll)
    return dll


def collect_profile(probe, sdk, work, name, spec):
    """Build a disposable diagnostic and archive its verified raw measurements."""
    dll = build_profile(probe, sdk, work, name, spec)
    driver, patches, provider = spec.inputs(probe)
    root = work / name
    folder = matrix.capture_trials(
        probe / "matrix",
        dll,
        root,
        spec.revision,
        (*driver, *patches, *provider),
        TRIALS,
        "1",
        "False",
    )
    dump(folder / "summary.json", profile(probe, folder, spec))


def collect(probe, sdk, work):
    """Collect independent profiles and compare stock-package binaries with matched controls."""
    work.mkdir()
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, ADAPTER.baseline, baseline / "sdk")
    build(probe / "matrix", baseline, patch=gate.patches(probe, gate.RUNS[0]))
    for name, spec in PROFILES.items():
        collect_profile(probe, sdk, work, name, spec)
    gate.collect_timing(probe, sdk, work, ADAPTER.candidate)
    reduction.collect_pairs(
        probe, sdk, work / "paired", [baseline, work / "ordinary"], study=ADAPTER
    )


def replay(probe):
    """Recompute all reports and require stock Npgsql on every primary timing path."""
    root = probe / "dispatch"
    reports = reduction.replay_comparison(
        probe, root, ADAPTER, probe / "inserts/handoff"
    )
    for name, spec in PROFILES.items():
        reports[name] = profile(probe, root / name, spec)
    stock = reports["profile"]["providerDigest"]
    if reports["layers"]["providerDigest"] == reports["wire"]["providerDigest"]:
        raise ValueError("Provider diagnostics used the same binary")
    for name in (
        *[study.name for study in gate.RUNS],
        "paired",
        "repeat",
        "force-conflict",
    ):
        if read_json(root / name / "inputs.json")["binaries"][PROVIDER] != stock:
            raise ValueError("Instrumented provider in timing run")
    reduction.verify_reports(root, reports)
    return reports


def main():
    """Replay saved evidence by default or collect both SDKs in a new scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} dispatch study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
