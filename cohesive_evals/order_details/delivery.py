"""Separate database durations, socket receives and worker resumption for typed pages."""

import gzip
import json
import re
import shutil
from statistics import mean, median
from typing import NamedTuple

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix, pagination
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, percentile
from cohesive_evals.order_details.placement import IMAGE, runner
from cohesive_evals.order_details.server import backend_rows, logged
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.postgres import IMAGE as POSTGRES
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

ARMS = ("csharp", "sdk", "csharpNoReset", "sdkNoReset")
MODES = ("logged", "split", "stock")


def hooks(source):
    """Pin the existing socket wrapper, provider markers and disposable page client."""
    return {
        name: sha(source.parent / name)
        for name in ("io/TailTiming.cs.in", "tail/sdk.patch", "socket/profile.patch")
    }


def collect(source, sdk, work, baseline):
    """Build the pinned diagnostic once and repeat on isolated databases with and without logging."""
    matrix.replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    export_sdk(sdk, revision, work / "sdk")
    adapter = work / "sdk/src/adapters/Cohesive.Adapters.Postgres"
    run("git", "apply", source.parent / "tail/sdk.patch", cwd=adapter)
    shutil.copy2(source.parent / "io/TailTiming.cs.in", adapter / "TailTiming.cs")
    client = build(source, work, patch=source.parent / "socket/profile.patch")
    return measure(source, work, revision, client)


def measure(source, work, revision, client):
    """Rotate logged and unlogged fixture order and retain only normalized server timings."""
    result = work / "results"
    result.mkdir(exist_ok=True)
    for index, trial in enumerate(TRIALS):
        for mode in MODES[index:] + MODES[:index]:
            name = f"{trial}-{mode}"
            print(name, flush=True)
            database = logged if mode == "logged" else verification_run
            env = (
                "ORDER_DETAILS_READER=" + ("recycled" if mode == "stock" else "split"),
            )
            with (
                runner("direct", []) as linux,
                database(work / name, "page-socket", matrix.WrongResult) as db,
            ):
                data = matrix.execute(
                    linux,
                    db,
                    client,
                    "0",
                    str(matrix.COUNT),
                    str(matrix.ROUNDS),
                    "socket",
                    env=env,
                )
                data["postgresImage"] = db.image_id
                data["runtimes"] = capture(
                    "docker", "exec", linux.name, "dotnet", "--list-runtimes"
                ).splitlines()
            data["mode"] = mode
            if mode == "logged":
                data["server"] = {}
                for label, info in data["before"].items():
                    (sql,) = info["plans"]
                    data["server"][label] = backend_rows(
                        work / name / "server.csv",
                        sql,
                        not label.endswith("NoReset"),
                        backend=info["pid"],
                    )[str(info["pid"])]
            (result / f"{name}.json.gz").write_bytes(
                gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
            )
    dump(
        result / "inputs.json",
        {
            "sdk": revision,
            "sources": matrix.sources(source),
            "hooks": hooks(source),
            "client": sha(client),
            "adapter": sha(client.parent / "Cohesive.Adapters.Postgres.dll"),
            "linux": IMAGE,
            "postgres": POSTGRES,
            "trials": {p.name: sha(p) for p in sorted(result.glob("*.json.gz"))},
        },
    )
    return result


class Timing(NamedTuple):
    """Name the connector-timer fields shared with the HTTP socket study."""

    entry: int
    execute: int
    start: int
    received: int
    delivered: int
    resumed: int
    backend: int
    ordinal: int
    first: int
    size: int
    reads: int
    immediate: int
    worker: int


def observations(data, mode, runtime):
    """Join one measured page to one execution using PID and per-connector order."""
    if (
        data["mode"] != mode
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["version"] != "17.10"
        or data["frequency"] != 1_000_000_000
        or data["postgresImage"] != runtime["postgres"]
        or data["runtimes"] != runtime["dotnet"]
        or data["cursors"] != pagination.CURSORS
        or set(data["before"]) != set(ARMS)
        or set(data["after"]) != set(ARMS)
        or len({s["pid"] for s in data["before"].values()}) != len(ARMS)
        or set(data.get("server", {})) != (set(ARMS) if mode == "logged" else set())
    ):
        raise ValueError("Unexpected page socket workload")
    statements = {}
    for label in ARMS:
        before, after = data["before"][label], data["after"][label]
        (sql,) = before["plans"]
        statements[label] = sql
        expected = matrix.COUNT * matrix.ROUNDS
        if (
            before["pid"] != after["pid"]
            or after["plans"] != {sql: before["plans"][sql] + expected}
            or (mode == "logged" and len(data["server"][label]) != expected)
        ):
            raise ValueError("Unexpected prepared page executions")
    if (
        any(statements[k] != statements[k + "NoReset"] for k in ("sdk", "csharp"))
        or statements["sdk"] == statements["csharp"]
    ):
        raise ValueError("Changed page SQL between socket controls")
    order = (
        (r, i, ARMS[(r + i + i // len(pagination.CURSORS) + j) % len(ARMS)])
        for r in range(matrix.ROUNDS)
        for i in range(matrix.COUNT)
        for j in range(len(ARMS))
    )
    for (r, i, label), row in zip(order, data["observations"], strict=True):
        fields = row["timing"].split(":")
        if len(fields) != len(Timing._fields):
            raise ValueError("Unexpected connector timer format")
        point = Timing(*map(int, fields))
        if (
            row["arm"] != label
            or row["round"] != r
            or row["i"] != i
            or point.backend != data["before"][label]["pid"]
            or point.ordinal != r * matrix.COUNT + i + 1
            or not 0
            < point.entry
            <= point.execute
            <= point.start
            <= point.received
            <= point.delivered
            <= point.resumed
            <= row["end"]
            or point.resumed == point.execute
            or not 0 < point.first <= point.size
            or point.reads < 1
            or min(point.immediate, point.worker) < 0
            or point.immediate + point.worker > point.reads
        ):
            raise ValueError("Invalid page socket timing")
        result = {
            "command": (point.resumed - point.execute) / 1000,
            "dispatch": (point.start - point.execute) / 1000,
            "socket": (point.received - point.start) / 1000,
            "handoff": (point.delivered - point.received) / 1000,
            "provider": (point.resumed - point.delivered) / 1000,
            "reads": point.reads,
            "worker": point.worker,
            "multiple": int(point.reads > 1),
            "size": point.size,
        }
        if mode == "logged":
            values = data["server"][label][point.ordinal - 1]
            if len(values) != (2 if label.endswith("NoReset") else 3) or any(
                type(v) is not int or v < 0 for v in values
            ):
                raise ValueError("Invalid PostgreSQL page durations")
            bind, execute = values[-2:]
            result.update(
                reset=values[0] if len(values) == 3 else 0, bind=bind, execute=execute
            )
        yield label, r, result


def describe(batches):
    """Compute stage means on all calls and on the same calls above each batch's p99."""
    rows = [v for batch in batches for v in batch]
    tail = []
    for batch in batches:
        limit = percentile([row["command"] for row in batch])
        tail.extend(row for row in batch if row["command"] >= limit)
    return {
        "calls": len(rows),
        "tailCalls": len(tail),
        "multipleReads": sum(v["multiple"] for v in rows),
        "workerCompletions": sum(v["worker"] for v in rows),
        "mean": {k: mean(v[k] for v in rows) for k in rows[0]},
        "tailMean": {k: mean(v[k] for v in tail) for k in rows[0]},
    }


def summarize(folder, source, baseline):
    """Replay all socket modes, matching prepared statements and timing data to each binary."""
    manifest = read_json(folder / "inputs.json")
    runtime = matrix.replay(baseline, source)["runtime"]
    files = {f"{trial}-{mode}.json.gz" for trial in TRIALS for mode in MODES}
    if (
        manifest["sdk"] != read_json(baseline / "inputs.json")["sdk"]
        or manifest["hooks"] != hooks(source)
        or manifest["sources"] != matrix.sources(source)
        or manifest["linux"] != IMAGE
        or manifest["postgres"] != POSTGRES
        or any(
            not re.fullmatch("[0-9a-f]{64}", manifest[key])
            for key in ("client", "adapter")
        )
        or manifest["trials"] != {name: sha(folder / name) for name in files}
    ):
        raise ValueError("Unexpected socket inputs")
    report = {}
    for mode in MODES:
        groups = {arm: [] for arm in ARMS}
        for trial in TRIALS:
            data = json.loads(
                gzip.decompress((folder / f"{trial}-{mode}.json.gz").read_bytes())
            )
            trial_rows = {arm: [[] for _ in range(matrix.ROUNDS)] for arm in ARMS}
            for arm, r, row in observations(data, mode, runtime):
                trial_rows[arm][r].append(row)
            for arm, batches in trial_rows.items():
                groups[arm].extend(batches)
        result = {arm: describe(batches) for arm, batches in groups.items()}
        for metric, stat in (("p50Us", median), ("p99Us", percentile)):
            values = {
                arm: [stat([row["command"] for row in batch]) for batch in batches]
                for arm, batches in groups.items()
            }
            for arm in ARMS:
                result[arm][metric] = median(values[arm])
            for arm in ("sdk", "csharp"):
                result[arm + "NoReset"][metric + "VsPooled"] = compare(
                    values[arm + "NoReset"], values[arm]
                )
        report[mode] = result
    return report


SESSION_ARMS = ("csharp", "sdk", "csharpSession", "sdkSession")


def summarize_sessions(folder, source, baseline):
    """Verify the 4-way comparison against the exact production matrix revision."""
    data = pagination.read_probe(folder, source, baseline, "page-session")
    if (
        data["frequency"] != 1_000_000_000
        or data["strategies"] != read_json(baseline / "summary.json")["strategies"]
    ):
        raise ValueError("Unexpected session timing inputs")
    return session_report(data["observations"])


def session_batches(observations, arms=SESSION_ARMS):
    """Require complete rotated batches and positive process allocation deltas."""
    order = (
        (r, cycle, arms[(offset + cycle + r) % len(arms)])
        for r in range(matrix.ROUNDS)
        for cycle in range(len(arms))
        for offset in range(len(arms))
    )
    for (r, cycle, label), row in zip(order, observations, strict=True):
        if (
            row["round"] != r
            or row["cycle"] != cycle
            or row["label"] != label
            or type(row["allocated"]) is not int
            or row["allocated"] <= 0
        ):
            raise ValueError("Invalid session comparison batch")
        yield label, r, row


def counter_batches(folder, source, baseline, study):
    """Verify diagnostic identity and projection choice before reading counters."""
    data = pagination.read_probe(folder, source, baseline, study)
    if data["strategies"] != read_json(baseline / "summary.json")["strategies"]:
        raise ValueError("Changed page strategies")
    return data["observations"]


COMMAND_TIMES = ("Setup", "Execute", "Read", "Finish")
COMMAND_BYTES = ("Input", "Conversion", "Slots", "Descriptor", "Binding")


def summarize_command(folder, source, baseline):
    """Verify retained command probe provenance, clock and strategies before attribution."""
    data = pagination.read_probe(folder, source, baseline, "command")
    if (
        data["frequency"] != 1_000_000_000
        or data["strategies"] != read_json(baseline / "summary.json")["strategies"]
    ):
        raise ValueError("Unexpected command profile clock or strategy")
    return command_report(
        data["observations"],
        copied=pagination.copies_command(read_json(baseline / "inputs.json")["sdk"]),
    )


def command_report(observations, *, copied):
    """Require complete rotations and reconcile synchronous counters against process totals."""
    labels = ("csharpSession", "sdkSession")
    rounds = 3 * matrix.ROUNDS
    groups = {label: [[] for _ in range(rounds)] for label in labels}
    expected = (
        (r, cycle, labels[(offset + cycle + r) % len(labels)])
        for r in range(rounds)
        for cycle in range(4)
        for offset in range(len(labels))
    )
    fields = set(COMMAND_TIMES + COMMAND_BYTES)
    for (r, cycle, label), batch in zip(expected, observations, strict=True):
        if (
            (batch["round"], batch["cycle"], batch["label"]) != (r, cycle, label)
            or len(batch["samples"]) != matrix.COUNT
            or type(batch["allocated"]) is not int
        ):
            raise ValueError("Invalid command batch")
        accounted = 0
        for sample in batch["samples"]:
            if (
                sample.keys() != fields
                or any(type(v) is not int or v < 0 for v in sample.values())
                or not sample["Execute"]
                or (
                    label == "csharpSession"
                    and any(sample[k] for k in COMMAND_BYTES if k != "Binding")
                )
                or (
                    label == "sdkSession"
                    and (
                        (copied and not (sample["Slots"] and sample["Descriptor"]))
                        or (not copied and sample["Slots"])
                    )
                )
            ):
                raise ValueError("Invalid command sample")
            accounted += sum(sample[k] for k in COMMAND_BYTES)
        if accounted > batch["allocated"]:
            raise ValueError("Command counters exceed process allocation")
        groups[label][r].extend(batch["samples"])

    return command_phases(groups, COMMAND_TIMES, COMMAND_BYTES)


POOL_TIMES = ("Setup", "Create", "Bind", "Execute", "Read", "Close", "Finish")


def pool_batches(observations):
    """Check complete rotations and bound command bytes by each process delta."""
    groups = {label: [[] for _ in range(matrix.ROUNDS)] for label in SESSION_ARMS}
    fields = {*POOL_TIMES, "CommandBytes"}
    for label, r, batch in session_batches(observations):
        samples = batch["samples"]
        if len(samples) != matrix.COUNT:
            raise ValueError("Invalid pool sample count")
        for sample in samples:
            if (
                sample.keys() != fields
                or any(type(v) is not int or v < 0 for v in sample.values())
                or not sample["Execute"]
            ):
                raise ValueError("Invalid pool sample")
        if sum(s["CommandBytes"] for s in samples) > batch["allocated"]:
            raise ValueError("Command counters exceed process allocation")
        groups[label][r].extend(samples)
    return groups


def summarize_pool_read(folder, source, baseline):
    """Attribute the slowest pages to disjoint stages across three serial trials."""
    groups = {label: [] for label in SESSION_ARMS}
    for path in pagination.repeated_probe(folder).values():
        data = pagination.read_probe(path, source, baseline, "pool-read")
        if (
            data["frequency"] != 1_000_000_000
            or data["strategies"] != read_json(baseline / "summary.json")["strategies"]
        ):
            raise ValueError("Unexpected pool clock or strategy")
        for label, batches in pool_batches(data["observations"]).items():
            groups[label].extend(batches)
    return command_phases(groups, POOL_TIMES, ("CommandBytes",))


def command_phases(groups, times, counters):
    """Compare matched readers and attribute complete slow calls to their own phases."""

    def duration(sample):
        """Sum disjoint wall-clock intervals for a single page."""
        return sum(sample[k] for k in times)

    report = {}
    for label, batches in groups.items():
        pages = sorted((s for batch in batches for s in batch), key=duration)
        # Select the same slow requests for every phase, never add marginal percentiles.
        tail = pages[-(len(pages) // 100) :]
        report[label] = {
            "pages": len(pages),
            "tailPages": len(tail),
            "longestInTail": {
                k: sum(max(times, key=s.__getitem__) == k for s in tail) for k in times
            },
            "roundP99Us": {
                k: median(percentile([s[k] for s in batch]) for batch in batches) / 1000
                for k in times
            },
            "outsideExecuteP99Us": median(
                percentile([duration(s) - s["Execute"] for s in batch])
                for batch in batches
            )
            / 1000,
            "bytes": {k: mean(s[k] for s in pages) for k in counters},
            "meanUs": {k: mean(s[k] for s in pages) / 1000 for k in times},
            "tailMeanUs": {k: mean(s[k] for s in tail) / 1000 for k in times},
            "tailMedianUs": {k: median(s[k] for s in tail) / 1000 for k in times},
        }
    for key, stat in (("p50Us", median), ("p99Us", percentile)):
        samples = {
            label: [stat([duration(s) for s in batch]) / 1000 for batch in batches]
            for label, batches in groups.items()
        }
        report[key] = {label: median(values) for label, values in samples.items()}
        if "sdk" in groups:
            report[key]["pooled"] = compare(samples["sdk"], samples["csharp"])
        report[key]["matched"] = compare(
            samples["sdkSession"], samples["csharpSession"]
        )
    return report


def rows_per_batch():
    """Count fixture rows independently from the SDK, including the partial page."""
    return sum(
        min(8, 1024 - pagination.CURSORS[index % len(pagination.CURSORS)])
        for index in range(matrix.COUNT)
    )


ROW_TIMES = ("Loop", "Advance", "Position", "Text", "Integer", "Acquire", "Charge")
ROW_LABELS = ("csharpSession", "sdkSession")


def summarize_text_pair(folder, source, baseline):
    """Isolate the short stream path using identical clocks on both SDK modes."""
    return summarize_row_loop(folder, source, baseline, "text-pair", "ShortFields")


def summarize_text_read(folder, source, baseline):
    """Separate provider setup, extraction and release for each reader revision."""
    sdk = read_json(baseline / "inputs.json")["sdk"]
    counter = (
        "Prepared"
        if sdk == pagination.CROSSOVER_CONTROLS["text-cross"]["inline"]
        else "Inline"
    )
    return summarize_row_loop(folder, source, baseline, "text-read", counter)


def summarize_row_loop(folder, source, baseline, study="row-loop", counter=None):
    """Check provenance before pooling row timings from independent clients."""
    trials = {}
    strategies = read_json(baseline / "summary.json")["strategies"]
    for name, path in pagination.repeated_probe(folder).items():
        data = pagination.read_probe(path, source, baseline, study)
        if data["frequency"] != 1_000_000_000 or data["strategies"] != strategies:
            raise ValueError("Unexpected row loop clock or strategy")
        trials[name] = row_batches(data["observations"], counter)
    return {
        "trials": {
            name: row_summary(batches, counter) for name, batches in trials.items()
        },
        "combined": row_summary(
            [batch for trial in trials.values() for batch in trial], counter
        ),
    }


TEXT_TIMES = ("Open", "Extract", "Release")


def row_batches(observations, counter=None):
    """Validate order, field counts and nested intervals, returning one record per round."""
    paired = counter == "ShortFields"
    labels = ("reader", "stream") if paired else ROW_LABELS
    size = rows_per_batch()
    batches = [{label: [] for label in labels} for _ in range(3 * matrix.ROUNDS)]
    order = (
        (r, cycle, labels[(offset + cycle + cycle // 2 + r) % len(labels)])
        for r in range(len(batches))
        for cycle in range(4)
        for offset in range(len(labels))
    )
    fields = {*ROW_TIMES, "Rows", "Strings", "Integers"}
    if paired:
        fields.add(counter)
    elif counter:
        fields.update((*TEXT_TIMES, counter))
    for (r, cycle, label), row in zip(order, observations, strict=True):
        costs = row["costs"]
        if (
            (row["round"], row["cycle"], row["label"]) != (r, cycle, label)
            or type(row["allocated"]) is not int
            or row["allocated"] <= 0
            or type(row["elapsed"]) is not int
            or costs.keys() != fields
            or any(type(v) is not int or v < 0 for v in costs.values())
            or (costs["Rows"], costs["Strings"], costs["Integers"])
            != (size, 2 * size, size)
        ):
            raise ValueError("Invalid row loop batch")
        # The path comparison disables nested clocks equally on both readers.
        positioned = cycle % 2 == 1 and label != "csharpSession"
        # Acquire and Charge sit inside Text. Never add them to the outer intervals.
        if (
            not 0 < costs["Loop"] <= row["elapsed"]
            or costs["Acquire"] + costs["Charge"] > costs["Text"]
            or sum(costs[k] for k in ("Advance", "Position", "Text", "Integer"))
            > costs["Loop"]
            or (cycle % 2 == 0 and any(costs[k] for k in ROW_TIMES if k != "Loop"))
            or (cycle % 2 and not all(costs[k] for k in ("Advance", "Text", "Integer")))
            or bool(costs["Position"]) != positioned
            or any(
                bool(costs[k]) != (positioned and not paired)
                for k in ("Acquire", "Charge")
            )
        ):
            raise ValueError("Invalid row loop intervals")
        if paired:
            if costs[counter] != (costs["Strings"] if label == "stream" else 0):
                raise ValueError("Unexpected short stream count")
        elif counter:
            check_text_costs(costs, counter, label, cycle)
        batches[r][label].append(costs)
    return batches


def check_text_costs(costs, counter, label, cycle):
    """Require valid per-field accounting without equating asynchronous and inline reads."""
    sdk = label == "sdkSession"
    if (
        costs[counter] > (costs["Strings"] if sdk else 0)
        or (not sdk or cycle % 2 == 0)
        and any(costs[k] for k in TEXT_TIMES)
        or (
            costs[counter] == costs["Strings"]
            and costs["Acquire"] != costs["Open"] + costs["Extract"]
        )
        or sum(costs[k] for k in TEXT_TIMES) + costs["Charge"] > costs["Text"]
    ):
        raise ValueError("Invalid text acquisition intervals")


def row_summary(rounds, counter=None):
    """Pair the two loop-only blocks per round and report detailed ns per returned row separately."""
    size = 2 * rows_per_batch()
    if counter == "ShortFields":
        return text_pair_summary(rounds, size)
    result = {}
    for mode, offset, keys in (("outer", 0, ("Loop",)), ("detail", 1, ROW_TIMES)):
        result[mode] = {}
        for key in keys:
            values = {
                label: [
                    sum(block[key] for block in r[label][offset::2]) / size
                    for r in rounds
                ]
                for label in ROW_LABELS
            }
            metric = {label: median(samples) for label, samples in values.items()}
            if key == "Loop":
                metric["matched"] = compare(
                    values["sdkSession"], values["csharpSession"]
                )
            result[mode][key] = metric
    if counter:
        # Both SDK text columns contribute, including calls with empty results in the loop cost.
        blocks = [r["sdkSession"] for r in rounds]
        result["text"] = {
            "fields": sum(b["Strings"] for group in blocks for b in group),
            counter: sum(b[counter] for group in blocks for b in group),
            "nsPerField": {
                key: median(
                    sum(b[key] for b in group[1::2]) / (2 * size) for group in blocks
                )
                for key in (*TEXT_TIMES, "Charge", "Text")
            },
        }
    return result


def text_pair_summary(rounds, size):
    """Compute within-round ratios for loops per row and text per field."""
    report = {}
    for key, offset, divisor in (("Loop", 0, size), ("Text", 1, 2 * size)):
        samples = {
            label: [sum(b[key] for b in r[label][offset::2]) / divisor for r in rounds]
            for label in ("reader", "stream")
        }
        report[key] = {
            "readerNs": median(samples["reader"]),
            "streamNs": median(samples["stream"]),
            "paired": compare(samples["stream"], samples["reader"]),
        }
    return report


def summarize_integers(folder, source, baseline):
    """Check the integer diagnostic against the selected native matrix."""
    return integer_report(counter_batches(folder, source, baseline, "integers"))


def integer_report(observations):
    """Check each field count and separate synchronous provider and boxing traffic."""
    fields = ("Fields", "Pending", "Reused", "Provider", "Boxing")
    totals = {arm: dict.fromkeys(fields, 0) for arm in SESSION_ARMS}
    expected = rows_per_batch()
    for label, _, row in session_batches(observations):
        sample = row["integers"]
        sdk = label in ("sdk", "sdkSession")
        if (
            set(sample) != set(fields)
            or any(type(value) is not int or value < 0 for value in sample.values())
            or sample["Fields"] != (expected if sdk else 0)
            or max(sample["Pending"], sample["Reused"]) > sample["Fields"]
            or (not sdk and any(sample.values()))
            or (sdk and sample["Boxing"] == 0)
            or (sample["Provider"] == 0) != (sample["Reused"] == sample["Fields"])
            or sample["Provider"] + sample["Boxing"] > row["allocated"]
        ):
            raise ValueError("Invalid integer accounting")
        for key in fields:
            totals[label][key] += sample[key]
    pages = matrix.ROUNDS * len(SESSION_ARMS) * matrix.COUNT
    return {
        arm: {
            "pages": pages,
            "fields": sample["Fields"],
            "pending": sample["Pending"],
            "zeroAllocation": sample["Reused"],
            "providerBytesPerPage": sample["Provider"] / pages,
            "boxingBytesPerPage": sample["Boxing"] / pages,
        }
        for arm, sample in totals.items()
    }


def summarize_buffers(folder, source, baseline):
    """Verify instrumented buffer counts against independent page sizes and counters."""
    return buffer_report(counter_batches(folder, source, baseline, "buffers"))


def buffer_report(observations):
    """Separate row storage from builder growth and the final immutable copy."""
    fields = ("Arrays", "Builders", "Growth", "Copies")
    totals = {arm: dict.fromkeys(fields, 0) for arm in SESSION_ARMS}
    expected = rows_per_batch()
    for label, _, row in session_batches(observations):
        sample = row["storage"]
        sdk = label in ("sdk", "sdkSession")
        if (
            set(sample) != {"Rows", "Pages", *fields}
            or any(type(v) is not int or v < 0 for v in sample.values())
            or sample["Rows"] != (expected if sdk else 0)
            or sample["Pages"] != (matrix.COUNT if sdk else 0)
            or (not sdk and any(sample.values()))
            or (sdk and min(sample["Arrays"], sample["Builders"]) == 0)
            or sum(sample[key] for key in fields) > row["allocated"]
        ):
            raise ValueError("Invalid row storage accounting")
        for key in fields:
            totals[label][key] += sample[key]
    pages = matrix.ROUNDS * len(SESSION_ARMS) * matrix.COUNT
    return {
        arm: {key: amount / pages for key, amount in values.items()}
        for arm, values in totals.items()
    }


def session_report(observations, arms=SESSION_ARMS):
    """Reduce the four rotated blocks to one paired observation per reader per round."""
    groups = {arm: [[] for _ in range(matrix.ROUNDS)] for arm in arms}
    for label, r, row in session_batches(observations, arms):
        if len(row["ticks"]) != matrix.COUNT or any(
            type(v) is not int or v <= 0 for v in row["ticks"]
        ):
            raise ValueError("Invalid session comparison batch")
        groups[label][r].append(row)

    def metrics(rows):
        """Keep p99 over all checked calls in the round, including empty pages."""
        ticks = [t for row in rows for t in row["ticks"]]
        return {
            "p50Us": median(ticks) / 1000,
            "p99Us": percentile(ticks) / 1000,
            "bytes": sum(row["allocated"] for row in rows) / len(ticks),
        }

    return {
        label: [metrics(rows) for rows in batches] for label, batches in groups.items()
    }


def session_summary(reports):
    """Combine independent trials by within-round ratios and expose each individual run."""
    pairs = {
        "sdkVsCsharp": ("sdk", "csharp"),
        "sessionVsPooled": ("sdkSession", "sdk"),
        "sessionVsCsharp": ("sdkSession", "csharp"),
        "matched": ("sdkSession", "csharpSession"),
        "csharpSessionVsPooled": ("csharpSession", "csharp"),
    }
    return reader_summary(reports, SESSION_ARMS, pairs)


def reader_summary(reports, arms, pairs):
    """Compare per-round elapsed time and allocation for the requested reader pairs."""
    result = {}
    for key in ("p50Us", "p99Us", "bytes"):
        values = {
            arm: [row[key] for trial in reports for row in trial[arm]] for arm in arms
        }
        result[key] = {arm: median(samples) for arm, samples in values.items()}
        for name, (current, baseline) in pairs.items():
            result[key][name] = compare(values[current], values[baseline])
    return result


RETURN_ARMS = ("task", "forward", "once", "csharp")
RETURN_PAIRS = {
    "onceVsTask": ("once", "task"),
    "onceVsForward": ("once", "forward"),
    "onceVsCsharp": ("once", "csharp"),
    "forwardVsTask": ("forward", "task"),
    "taskVsCsharp": ("task", "csharp"),
}


def return_samples(rows):
    """Validate return markers inside each timed call and group by reader and round."""
    groups = {
        arm: [[] for _ in range(matrix.ROUNDS)]
        for arm in RETURN_ARMS
        if arm != "csharp"
    }
    for arm, r, batch in session_batches(rows, RETURN_ARMS):
        samples = batch["samples"]
        if arm == "csharp":
            if samples is not None:
                raise ValueError("Unexpected return markers on C#")
            continue
        if not isinstance(samples, list) or len(samples) != matrix.COUNT:
            raise ValueError("Missing return samples")
        for sample, elapsed in zip(samples, batch["ticks"], strict=True):
            if (
                not isinstance(sample, dict)
                or sample.keys()
                != {"Completion", "Caller", "CompletionHop", "CallerHop"}
                or any(
                    type(sample[k]) is not int or sample[k] < 0
                    for k in ("Completion", "Caller")
                )
                or any(
                    type(sample[k]) is not bool for k in ("CompletionHop", "CallerHop")
                )
                or sample["Completion"] + sample["Caller"] > elapsed
                or (arm == "forward" and (sample["Caller"] or sample["CallerHop"]))
            ):
                raise ValueError("Invalid return markers")
        groups[arm][r].extend(samples)
    return groups


def return_report(groups):
    """Count observed thread changes and pair stage timings within each round."""
    result = {"threads": {}}
    for arm, batches in groups.items():
        calls = [s for batch in batches for s in batch]
        result["threads"][arm] = {
            "calls": len(calls),
            "completionChanges": sum(s["CompletionHop"] for s in calls),
            "callerChanges": sum(s["CallerHop"] for s in calls),
        }
    for phase in ("Completion", "Caller", "Total"):
        # A forwarded Task has only one consumer and therefore no wrapper interval.
        durations = {
            arm: [
                [
                    s["Completion"] + s["Caller"] if phase == "Total" else s[phase]
                    for s in batch
                ]
                for batch in batches
            ]
            for arm, batches in groups.items()
            if phase == "Total" or arm != "forward"
        }
        result[phase] = {}
        for metric, stat in (("p50Us", median), ("p99Us", percentile)):
            values = {
                arm: [stat(batch) / 1000 for batch in batches]
                for arm, batches in durations.items()
            }
            result[phase][metric] = {
                "median": {arm: median(times) for arm, times in values.items()},
                "onceVsTask": compare(values["once"], values["task"]),
            }
    return result


def summarize_returns(folder, source, baseline, study):
    """Replay the timing diagnostic, allocation blocks or per-call rotation."""
    trials = {}
    reports = []
    combined = {arm: [] for arm in RETURN_ARMS if arm != "csharp"}
    for name, path in pagination.repeated_probe(
        folder, pagination.probe_trials(study)
    ).items():
        data = pagination.read_probe(path, source, baseline, study)
        if (
            data["frequency"] != 1_000_000_000
            or data["strategies"] != read_json(baseline / "summary.json")["strategies"]
        ):
            raise ValueError("Unexpected return timing inputs")
        rows = data["observations"]
        if study in pagination.RETURN_CROSSOVERS:
            trials[name] = pagination.checked_crossover(
                rows, ("task", "forward"), candidate="once"
            )
            continue
        report = session_report(rows, RETURN_ARMS)
        reports.append(report)
        trials[name] = {"readers": reader_summary([report], RETURN_ARMS, RETURN_PAIRS)}
        if study == "return-path":
            groups = return_samples(rows)
            trials[name]["return"] = return_report(groups)
            for arm, batches in groups.items():
                combined[arm].extend(batches)
    if study in pagination.RETURN_CROSSOVERS:
        return pagination.crossover_summary(trials, ("task", "forward"))
    result = {
        "trials": trials,
        "readers": reader_summary(reports, RETURN_ARMS, RETURN_PAIRS),
    }
    if study == "return-path":
        result["return"] = return_report(combined)
    return result
