"""Measure small native lookups in separately instrumented Release builds."""

import argparse
import json
import shutil
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.build import Builder
from cohesive_evals.order_details.experiments import (
    BUILD,
    REGISTRY,
    ROUNDS,
    TYPED_BINDING,
)
from cohesive_evals.order_details.fixture import PROJECT, indexed_layout
from cohesive_evals.order_details.prepared import check_readers, checked_hosts
from cohesive_evals.order_details.sampling import (
    BATCH,
    batch,
    opened,
    prepared_snapshot,
    schedule,
)
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
PROBES = HERE / "fixed-cost/native"
BINDING_ENTRIES = {TYPED_BINDING: HERE / "parameters/typed-entry.patch"}
STAGES = ("bind", "decode", "order", "json")


def readers(study):
    """Compare both adapters only when they execute the same SQL."""
    conventional, control, candidate = study.labels
    if study.lookups[control] == study.lookups[candidate]:
        return study.labels
    return conventional, candidate


def instrument(source, *, revision):
    """Add synchronous stage counters to an exported SDK, failing on any patch drift."""
    adapter = source / "src/adapters/Cohesive.Adapters.Postgres"
    # The typed overload changed one line of context at the binding entry.
    # Keep the timestamp before command creation in both exports.
    flags = []
    if entry := BINDING_ENTRIES.get(revision):
        run("git", "apply", entry, cwd=adapter)
        flags.append("--exclude=PostgresQueryRowsReader.cs")
    run("git", "apply", *flags, PROBES / "reader.patch", cwd=adapter)
    shutil.copyfile(PROBES / "StageProbe.cs.in", adapter / "StageProbe.cs")


def rotation(labels):
    """Return one balanced sequence per round for the selected hosts."""
    if len(labels) == 2:
        return [
            label
            for i in range(ROUNDS)
            for label in (labels if i % 2 == 0 else reversed(labels))
        ]
    return [label for label, _ in schedule(labels, ("small",), ROUNDS)]


def build(work, sdk, study):
    """Export clean SDK code and instrument only disposable diagnostic hosts."""
    builder = Builder(HERE, HERE.parents[1] / "conditions")

    if work.is_relative_to(HERE.parents[3]):
        raise ValueError("Select a working directory outside the evaluation checkout")
    work.mkdir()
    spec = REGISTRY[study]
    source = builder.build_inputs(work, sdk, study)
    builder.stage_files(work, spec.build)
    instrument(source, revision=spec.study.revision)
    for label in ("conventional", spec.study.labels[-1]):
        builder.build_service(work, study, label, source)
        service = work / "conditions" / label
        project = service / PROJECT
        if label == "conventional":
            run("git", "apply", PROBES / "control.patch", cwd=project.parent)
            shutil.copyfile(
                PROBES / "StageProbe.cs.in", project.parent / "StageProbe.cs"
            )
        run("git", "apply", PROBES / "snapshot.patch", cwd=project.parent)
        run(
            "dotnet",
            "build",
            project,
            "--no-restore",
            *BUILD,
            cwd=service,
            timeout=300,
        )

    if readers(spec.study) == spec.study.labels:
        _, control, candidate = spec.study.labels
        shutil.copytree(work / "conditions" / candidate, work / "conditions" / control)
        builder.adapters(work, sdk, spec, instrument=instrument)


def snapshot(client):
    """Read and reset the per-stage counters outside timed requests."""
    client.request("GET", "/__probe/stages")
    response = client.getresponse()
    if response.status != 200:
        raise RuntimeError("Stage counters unavailable")
    return json.loads(response.read())


def probe_hashes(study):
    """Hash every change applied to the disposable reader sources."""
    files = [
        PROBES / name
        for name in (
            "reader.patch",
            "control.patch",
            "snapshot.patch",
            "StageProbe.cs.in",
        )
    ]
    for revision in (study.baseline, study.revision):
        if entry := BINDING_ENTRIES.get(revision):
            files.append(entry)
    return {f.name: sha(f) for f in files}


def collect(work, study, output):
    """Alternate host order after normal fixture verification and auto-prepare warmup."""
    spec = REGISTRY[study].study
    output.mkdir()
    labels = readers(spec)
    reference = {}
    hosts = {}
    samples = []
    with ExitStack() as stack:
        clients = {}
        for label in labels:
            client, meta = opened(
                stack, work, output, label, "native", True, reference, keys=spec.keys
            )
            clients[label] = client
            hosts[label] = dict(meta, before=prepared_snapshot(client))
            snapshot(client)
        for label in rotation(labels):
            client = clients[label]
            batch(client, "small", reference, BATCH)
            samples.append({"label": label, **snapshot(client)})
        for label, client in clients.items():
            hosts[label]["after"] = prepared_snapshot(client)
    return {
        "sdk": read_json(work / "sdk.json"),
        "probes": probe_hashes(spec),
        "hosts": hosts,
        "samples": samples,
    }


def microseconds(row, name):
    """Return the elapsed time per accepted invocation for one stage in a batch."""
    return row[name]["ticks"] * 1e6 / row["frequency"] / row[name]["calls"]


def report(data):
    """Reject changed queries or incomplete calls before computing median batch means."""
    sdk = data["sdk"]
    study = REGISTRY[sdk["experiment"]].study
    labels = readers(study)
    if (
        sdk["revision"] != study.revision
        or sdk["baseline"] != study.baseline
        or tuple(sdk["labels"]) != study.labels
        or sdk["changes"]
    ):
        raise ValueError("Unexpected profile revision")
    if [row["label"] for row in data["samples"]] != rotation(labels):
        raise ValueError("Unbalanced profile")
    if data["probes"] != probe_hashes(study):
        raise ValueError("Instrumentation changed")
    if set(data["hosts"]) != set(labels):
        raise ValueError("Unexpected readers")
    # Share the prepared-statement and execution checks, with only one timed key.
    scope = replace(
        study,
        keys=("small",),
        labels=labels,
        lookups={label: study.lookups[label] for label in labels},
    )
    verified = checked_hosts({"engine": "native", "hosts": data["hosts"]}, scope)
    reference = verified["conventional"]
    result = {}
    for label in labels:
        host = verified[label]
        if (
            host["seed"] != reference["seed"]
            or host["version"] != reference["version"]
            or host["layout"] != indexed_layout(label)
        ):
            raise ValueError("Inconsistent fixture")
        if host["lookup"]["statementSha256"] != study.lookups[label].sql_sha256:
            raise ValueError("Unexpected profile SQL")
        rows = [s for s in data["samples"] if s["label"] == label]
        result[label] = {}
        for name in STAGES:
            if any(
                r[name]["calls"] + r[name]["moved"] != BATCH
                or not 0 <= r[name]["moved"] <= BATCH * 0.01
                or min(r["frequency"], r[name]["ticks"]) <= 0
                or r[name]["allocated"] < 0
                for r in rows
            ):
                raise ValueError(f"Incomplete stage {label}/{name}")
            result[label][name] = {
                "us": median(microseconds(r, name) for r in rows),
                "bytes": median(r[name]["allocated"] / r[name]["calls"] for r in rows),
                "moved": sum(r[name]["moved"] for r in rows),
            }
    return result


def changes(data, candidate, control):
    """Pair the same round across readers and summarize time ratios and differences."""

    def times(label, name):
        """Collect batch means in trial and round order."""
        return [
            microseconds(row, name)
            for trial in data
            for row in trial["samples"]
            if row["label"] == label
        ]

    result = {}
    for name in STAGES:
        new = times(candidate, name)
        old = times(control, name)
        result[name] = {
            **compare(new, old),
            "deltaUs": median(a - b for a, b in zip(new, old, strict=True)),
        }
    return result


def paired(data, manifest):
    """Check each profile and compare same-round stage means across the three trials."""
    if len(data) != len(TRIALS):
        raise ValueError("Expected three paired profiles")
    experiment = data[0]["sdk"]["experiment"]
    study = REGISTRY[experiment].study
    if readers(study) != study.labels:
        raise ValueError("Expected matched SDK lookups")
    trials = [report(trial) for trial in data]
    for trial in data:
        if (
            trial["sdk"]["experiment"] != experiment
            or trial["hosts"] != data[0]["hosts"]
        ):
            raise ValueError("Changed profile inputs")
    conventional, control, candidate = study.labels
    scope = replace(study, keys=("small",))
    hosts = checked_hosts({"engine": "native", "hosts": data[0]["hosts"]}, scope)
    check_readers(manifest, hosts, study)
    return {
        "trials": trials,
        "byTrial": [changes([trial], candidate, control) for trial in data],
        "paired": changes(data, candidate, control),
        "vsConventional": changes(data, candidate, conventional),
    }


def summary(initial, trials, manifest):
    """Replay the original two-reader diagnosis and the independent SDK comparison."""
    if (
        initial["sdk"]["experiment"] != "equality"
        or not trials
        or trials[0]["sdk"]["experiment"] != "buffered"
    ):
        raise ValueError("Unexpected initial study")
    conventional, previous = readers(REGISTRY["equality"].study)
    return {
        "initial": report(initial),
        "initialDeltas": changes([initial], previous, conventional),
        **paired(trials, manifest),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument(
        "--study", choices=("equality", "buffered", "binding"), default="buffered"
    )
    args = parser.parse_args()
    path = args.path.resolve()
    if args.sdk:
        build(path, args.sdk.resolve(), args.study)
        count = len(readers(REGISTRY[args.study].study))
        for name in TRIALS if count == 3 else ("first",):
            data = collect(path, args.study, path / name)
            dump(path / name / "stages.json", data)
            print(json.dumps(report(data), indent=2), flush=True)
    elif path.is_file():
        print(json.dumps(report(read_json(path)), indent=2))
    if path.is_dir() and (not args.sdk or count == 3):
        trials = [read_json(path / trial / "stages.json") for trial in TRIALS]
        manifest = read_json(path / "readers.json")
        if (path / "before.json").is_file():
            results = summary(read_json(path / "before.json"), trials, manifest)
        else:
            results = paired(trials, manifest)
        saved = path / "profile.json"
        if saved.exists() and results != read_json(saved):
            raise ValueError("Saved stage summary differs from replay")
        print(json.dumps(results, indent=2))
