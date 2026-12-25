"""Attribute the shared-key write interval to provider stages and PostgreSQL protocol work."""

import argparse
import csv
import gzip
import io
import json
import re
import shutil
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from statistics import mean

from cohesive_evals import order_batching as batches
from cohesive_evals import order_completion
from cohesive_evals import order_insert_dispatch as dispatch
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS

COMMANDS = batches.STUDIES["commands"]
DEFAULT = replace(COMMANDS, overlays=(*COMMANDS.overlays, "result/result.patch"))
PAIRED = replace(
    batches.PAIR, timed_commands=True, overlays=(*DEFAULT.overlays, "result/tag.patch")
)
INLINE = (order_completion.SWITCH + "=1",)
SCHEDULES = {
    "default": (DEFAULT, ()),
    "inline": (DEFAULT, INLINE),
    "paired": (PAIRED, ()),
}
CLOCKS = (
    "Entry",
    "Prepared",
    "Activity",
    "Begin",
    "Send",
    "Sent",
    "Receive",
    "Posted",
    "Received",
    "Result",
    "Closing",
    "End",
)
STAGES = {
    "preActivityUs": ("Entry", "Activity"),
    "submitUs": ("Activity", "Posted"),
    "waitUs": ("Posted", "Received"),
    "firstResultUs": ("Received", "Result"),
    "consumeUs": ("Result", "Closing"),
    "closeUs": ("Closing", "End"),
    "processingUs": ("Received", "End"),
    "activityUs": ("Activity", "End"),
    "providerUs": ("Entry", "End"),
}
EF_TABLES = ("orders", "outbox", "reservations", "stock")


def provider(probe):
    """Return the ordered patches against the pinned upstream source archive."""
    return (
        probe / "dispatch/npgsql.patch",
        probe / "dispatch/socket-provider.patch",
        probe / "completion/receive-provider.patch",
        probe / "result/result-provider.patch",
    )


def point(item):
    """Reject incomplete, multi-read or out-of-order third-command measurements."""
    w = item["Write"]
    ticks = [w[key] for key in CLOCKS]
    if (
        w["Reads"] != 1
        or type(w["Reads"]) is not int
        or type(w["Ready"]) is not bool
        or any(
            type(t) is not int or t <= 0 for t in (*ticks, w["Sender"], w["Receiver"])
        )
        or any(a > b for a, b in pairwise(ticks))
        or w["End"] - w["Activity"] != item["Commands"][2]
    ):
        raise ValueError("Invalid write response clocks")
    return w


def analyze(probe, name, study, env):
    """Pair stage means within validated rounds. Raw Npgsql uses four separate writes."""
    folder = probe / "result" / name
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sdk"] != study.revision
        or tuple(manifest.get("environment", ())) != env
    ):
        raise ValueError("Wrong runtime or SDK for response profile")
    files = (*batches.inputs_for(probe, study), *provider(probe))
    trials = matrix.verified_trials(folder, probe / "matrix", files, TRIALS)
    first = trials[TRIALS[0]]
    rows = []
    totals = {arm: {"reads": 0, "ready": 0, "switches": 0} for arm in study.strategies}
    for index, trial in enumerate(TRIALS):
        data = trials[trial]
        if data["commands"] != first["commands"]:
            raise ValueError("Changed SQL in response profile")
        # checked validates order and cardinality before each round is consumed.
        samples = iter(data["samples"])
        for _, batch in batches.checked(data, index, False, study):
            for _ in batch:
                sample = next(samples)
                arm = sample["arm"]
                points = [point(item) for item in sample["intervals"]]
                count = totals[arm]
                count["reads"] += len(points)
                count["ready"] += sum(w["Ready"] for w in points)
                count["switches"] += sum(w["Sender"] != w["Receiver"] for w in points)
                for metric, (start, end) in STAGES.items():
                    batch[arm][metric] = mean(w[end] - w[start] for w in points) / 1000
            rows.append(batch)
    return {
        "orders": sum(t["reads"] for t in totals.values()),
        "counts": totals,
        "sdkOver": {
            arm: batches.effect(rows, arm, STAGES) for arm in (study.control, "ef")
        },
    }, first


OPTIONS = (
    "-c",
    "logging_collector=on",
    "-c",
    "log_destination=csvlog",
    "-c",
    "log_min_duration_statement=0",
    "-c",
    "log_directory=/tmp",
    "-c",
    "log_filename=profile.log",
    "-c",
    "log_rotation_size=0",
    "-c",
    "log_parameter_max_length=0",
)


def capture_server(client, folder):
    """Run the paired build under protocol logging. Keep durations without parameter data."""
    with (
        matrix.runner("direct", []) as linux,
        matrix.verification_run(
            folder, "response", matrix.WrongResult, server_args=OPTIONS
        ) as db,
    ):
        data = matrix.execute(
            linux, db, client, "0", str(matrix.COUNT), str(matrix.ROUNDS), "False"
        )
        raw = matrix.capture("docker", "exec", db.container, "cat", "/tmp/profile.csv")
        commands = data["commands"]
        timings = {}
        for record in csv.reader(io.StringIO(raw)):
            if len(record) < 14:
                continue
            m = re.match(
                r"duration: ([0-9.]+) ms  (parse|bind|execute) [^:]+: (.*)",
                record[13],
                re.DOTALL,
            )
            if not m:
                continue
            ms, phase, text = m.groups()
            if text == commands["sdk"][-1]:
                label = "sdk"
            elif text == commands["scalar"][-1]:
                label = "scalar"
            elif text.startswith(
                (
                    "INSERT INTO orders (",
                    "INSERT INTO reservations (",
                    "INSERT INTO outbox (",
                    "UPDATE stock SET available = ",
                )
            ):
                label = text.split()[1 if text.startswith("UPDATE") else 2]
            else:
                continue
            timings.setdefault(label, {}).setdefault(phase, []).append(
                round(float(ms) * 1000)
            )
        return {
            "options": OPTIONS,
            "client": sha(client),
            "image": db.image_id,
            "commands": commands,
            "timings": timings,
        }


def protocol(path, trial):
    """Check the independent logged run against the paired executable and SQL."""
    with gzip.open(path) as stream:
        log = json.load(stream)
    data = log["timings"]
    if (
        tuple(log["options"]) != OPTIONS
        or log["commands"] != trial["commands"]
        or log["image"] != trial["postgresImage"]
        or log["client"] != trial["client"]
        or set(data) != {"sdk", "scalar", *EF_TABLES}
    ):
        raise ValueError("Changed PostgreSQL protocol capture")
    report = {}
    for arm, phases in data.items():
        if set(phases) != {"parse", "bind", "execute"}:
            raise ValueError("Missing protocol stage")
        report[arm] = {}
        for phase, values in phases.items():
            if (
                not values
                or any(type(v) is not int or v < 0 for v in values)
                or (
                    phase != "parse"
                    and len(values) < matrix.COUNT * (matrix.ROUNDS + 2)
                )
            ):
                raise ValueError("Invalid PostgreSQL duration series")
            report[arm][phase] = {"samples": len(values), "meanUs": mean(values)}
    return {
        "sha256": sha(path),
        "statements": report,
        "efExecuteSumUs": sum(report[t]["execute"]["meanUs"] for t in EF_TABLES),
    }


def summarize(probe):
    """Check binary reuse and the exact statement from each published SDK."""
    root = probe / "result"
    reports = {}
    captures = {}
    binaries = {}
    for name, (study, env) in SCHEDULES.items():
        reports[name], captures[name] = analyze(probe, name, study, env)
        binaries[name] = read_json(root / name / "inputs.json")["binaries"]
    if (
        binaries["default"] != binaries["inline"]
        or binaries["default"]["Npgsql.dll"] != binaries["paired"]["Npgsql.dll"]
    ):
        raise ValueError("Changed provider or inline build")
    prior = captures["default"]["commands"]
    pair = captures["paired"]["commands"]
    stock = matrix.verified_trials(
        root / "profile",
        probe / "matrix",
        batches.inputs_for(probe, batches.STUDIES["result-commands"]),
        TRIALS,
    )
    inputs = read_json(root / "profile" / "inputs.json")
    if (
        inputs["sdk"] != batches.RESULT.revision
        or inputs["binaries"]["Npgsql.dll"] == binaries["paired"]["Npgsql.dll"]
        or captures["inline"]["commands"] != prior
        or pair["scalar"] != prior["sdk"]
        or any(
            pair[arm] != trial["commands"][arm]
            for trial in stock.values()
            for arm in ("sdk", "ef", "csharp")
        )
    ):
        raise ValueError("Control SQL differs from the published comparison")
    for study in (batches.RESULT, batches.PAIR):
        for schedule in study.schedules:
            folder = probe / study.folder / schedule
            manifest = read_json(folder / "inputs.json")
            if manifest["binaries"]["Npgsql.dll"] != inputs["binaries"]["Npgsql.dll"]:
                raise ValueError("Changed stock provider across schedules")
            expected = pair if study == batches.PAIR else stock[TRIALS[0]]["commands"]
            trials = matrix.verified_trials(
                folder, probe / "matrix", batches.inputs_for(probe, study), TRIALS
            )
            if any(t["commands"] != expected for t in trials.values()):
                raise ValueError("Changed SQL between diagnostic and throughput runs")
    reports["protocol"] = protocol(root / "protocol.json.gz", captures["paired"])
    return reports


def collect(probe, sdk, work):
    """Capture diagnostic trials separately from all stock-provider comparisons."""
    work.mkdir()
    patches = provider(probe)
    baseline = work / "default"
    baseline.mkdir()
    original = batches.build(probe, sdk, baseline, DEFAULT)
    dispatch.instrument(work, patches, original)
    for name, (study, env) in SCHEDULES.items():
        folder = work / name
        if folder != baseline:
            folder.mkdir()
        client = original
        if study.sdk_patches:
            client = batches.build(probe, sdk, folder, study)
            shutil.copy2(original.parent / "Npgsql.dll", client.parent / "Npgsql.dll")
        matrix.capture_trials(
            probe / "matrix",
            client,
            folder,
            study.revision,
            (*batches.inputs_for(probe, study), *patches),
            TRIALS,
            "False",
            env=env,
        )
        if study.sdk_patches:
            result = capture_server(client, work / "protocol")
            (work / "protocol.json.gz").write_bytes(
                gzip.compress(json.dumps(result).encode(), mtime=0)
            )


def main():
    """Replay the published response study or collect into a fresh directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        if summarize(probe) != read_json(probe / "result/summary.json"):
            raise ValueError("Stale write response summary")
        print("Verified provider clocks and PostgreSQL durations")
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error("Use --sdk and a new --work directory outside the probe together")


if __name__ == "__main__":
    main()
