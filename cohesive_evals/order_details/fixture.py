"""Compare serialized Order Details reads with one isolated PostgreSQL instance per host."""

import json
import random
import selectors
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details.experiments import LABELS, REGISTRY
from cohesive_evals.order_details.placement import HOST, local_env
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

PROJECT = Path("src/Fulfillment.Application/Fulfillment.Application.csproj")
BIN = PROJECT.parent / "bin/Release/net10.0"
APP = PROJECT.with_suffix(".dll").name
AUTO_PREPARE_MIN_USAGES = 12
COUNTS = {
    "empty": 0,
    "small": 8,
    "wide": 512,
    "random": 512,
    "unicode": 4,
    "limit": 1000,
    "over": 1001,
}
TIMED = ("empty", "small", "wide", "random")
BACKGROUND_ORDERS = 4096
CHUNK_COUNT = 1025


def plan_nodes(plan):
    """Walk an EXPLAIN tree, including bitmap index children."""
    yield plan
    for child in plan.get("Plans", []):
        yield from plan_nodes(child)


def control(process, command=None):
    """Ask the database helper for one bounded reply, failing on timeout or exit."""
    if command:
        process.stdin.write(command + "\n")
        process.stdin.flush()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        if not selector.select(20):
            raise TimeoutError(command)
    return json.loads(process.stdout.readline())


def fixture(counts):
    """Generate shuffled source rows and independent expectations in UTF-16 order."""
    data = {"orders": [], "inventory": [], "reservations": []}
    for i in range(64):
        data["inventory"].append(
            {"sku": f"sku-{i:03}", "available": (i * 13 + 5) % 131}
        )
    expected = {"missing": (404, None)}
    randomizer = random.Random(635)
    for key, n in counts.items():
        order = {"id": key, "status": "Draft" if key == "empty" else "Submitted"}
        data["orders"].append(order)
        views = []
        ids = [f"r-{key}-{j:04}" for j in range(n)]
        if key == "random":
            ids = [randomizer.randbytes(16).hex() for _ in ids]
        if key == "unicode":
            ids = ["\ue000", "\U00010000", "A", "a"]
        for j, identifier in enumerate(ids):
            sku = data["inventory"][(j * 3) % 64]
            row = {"id": identifier, "sku": sku["sku"], "quantity": 1 + j % 5}
            data["reservations"].append(dict(row, orderId=key))
            views.append(dict(row, availableStock=sku["available"]))
        views.sort(key=lambda r: r["id"].encode("utf-16-be"))
        expected[key] = (
            (200, dict(order, reservations=views))
            if n <= 1000
            else (422, {"code": "ReadResultTooLarge"})
        )
    randomizer.shuffle(data["reservations"])
    return data, expected


@dataclass(frozen=True)
class Database:
    """Retain endpoint and Npgsql settings separately until the service is placed."""

    port: int
    options: str

    def dsn(self, host="127.0.0.1", port=None):
        """Render the selected database address without parsing option values."""
        return f"Host={host};Port={self.port if port is None else port};{self.options}"


@contextmanager
def database(output, engine, work, *, pool_size=1, native=None):
    """Start the pinned Docker image or the explicitly selected disposable PGlite server."""
    if engine == "native":
        with (native or verification_run)(
            output / "postgres", "order-details", ()
        ) as db:
            yield (
                Database(
                    db.port,
                    "Username=postgres;Database=postgres;"
                    f"Password=fixture-only;Maximum Pool Size={pool_size}"
                    + (f";Minimum Pool Size={pool_size}" if pool_size > 1 else ""),
                ),
                None,
                db.image_id,
                db.container,
            )
        return
    with (output / "pg.log").open("w") as log:
        pg = subprocess.Popen(
            ["node", work / "postgres.mjs"],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        )
        try:
            meta = control(pg)
            port = meta["address"].split(":")[-1]
            connection = Database(
                int(port),
                "Username=postgres;Database=postgres;"
                "GSS Encryption Mode=Disable;SSL Mode=Disable;Maximum Pool Size=1",
            )
            yield connection, pg, meta["version"], None
        finally:
            if pg.poll() is None:
                pg.terminate()
                pg.wait(10)


@contextmanager
def application(
    folder,
    output,
    seed,
    engine,
    prepare,
    *,
    setup=None,
    trace_samples=False,
    pool_size=1,
    native=None,
    placement=HOST,
):
    """Use the application's seeder, then serve its unchanged endpoints on loopback."""
    output.mkdir()
    dll = folder / BIN / APP
    # Timed, guarded and allocation hosts sit two levels under the scratch root.
    with database(
        output, engine, folder.parents[1], pool_size=pool_size, native=native
    ) as (
        connection,
        pg,
        version,
        container,
    ):
        env = {
            "ConnectionStrings__Orders": connection.dsn(),
            "ASPNETCORE_ENVIRONMENT": "Production",
            "DOTNET_HOSTBUILDER__RELOADCONFIGONCHANGE": "false",
            "DOTNET_USE_POLLING_FILE_WATCHER": "1",
            "Logging__LogLevel__Default": "Warning",
        }
        # The launcher owns the reader label, even when the host inherits environment settings.
        env["ORDER_DETAILS_READER"] = folder.name
        env["Logging__LogLevel__Microsoft.Hosting.Lifetime"] = "Information"
        with (output / "seed.log").open("w") as seedlog:
            run(
                "dotnet",
                dll,
                "--seed",
                seed,
                cwd=folder,
                env=local_env(**env, FULFILLMENT_SETUP="1"),
                stdout=seedlog,
                stderr=seedlog,
                timeout=180,
            )
        if container:
            capture(
                "docker",
                "exec",
                container,
                "psql",
                "-U",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "ANALYZE",
            )
        else:
            control(pg, "analyze")
        if setup is not None:
            setup(pg, container)
        if trace_samples:
            env.update(
                DOTNET_EnableEventPipe="1",
                DOTNET_EventPipeOutputPath=str(output.resolve() / "sample.nettrace"),
                DOTNET_EventPipeConfig="Microsoft-Windows-DotNETRuntime:0x11:5,ReaderProbe:0xffffffffffffffff:5"
                if trace_samples == "allocations"
                else "Microsoft-DotNETCore-SampleProfiler:0x0:4,Microsoft-Windows-DotNETRuntime:0x10:4,ReaderProbe:0xffffffffffffffff:5",
            )
        env["ConnectionStrings__Orders"] = placement.connection(
            folder.name, connection, container
        )
        if prepare:
            env["ConnectionStrings__Orders"] += (
                f";Max Auto Prepare=32;Auto Prepare Min Usages={AUTO_PREPARE_MIN_USAGES}"
            )
        with placement.application(folder, output, dll, env) as conn:
            yield conn, pg, version


def request(conn, key):
    """Read one entire response over a persistent HTTP/1.1 connection."""
    conn.request("GET", f"/orders/{key}/details")
    response = conn.getresponse()
    return response.status, response.read()


def services(conditions):
    """Resolve the ordered service labels present in a scratch comparison."""
    manifest = conditions.parent / "sdk.json"
    if not manifest.exists():
        return LABELS
    return REGISTRY[read_json(manifest)["experiment"]].study.labels


def checked(connection, key, reference):
    """Measure the HTTP request and fully buffered response, excluding equality checks."""
    before = time.perf_counter_ns()
    result = request(connection, key)
    elapsed = time.perf_counter_ns() - before
    if result != reference:
        raise ValueError(f"Changed response for {key}, status {result[0]}")
    return elapsed


def check(connection, expected, reference):
    """Validate each HTTP response against the independently generated hierarchy and across hosts."""
    for key, target in expected.items():
        status, body = request(connection, key)
        if (status, json.loads(body) if body else None) != target:
            raise ValueError(
                f"Wrong response for {key}, status {status}, length {len(body)}"
            )
        if reference.setdefault(key, (status, body)) != (status, body):
            raise ValueError(f"Wire mismatch on {key}")


def expanded_counts(counts=COUNTS, background=BACKGROUND_ORDERS):
    """Count child rows and nonempty owners after cloning the small order."""
    return {
        "reservations": sum(counts.values()) + background * counts["small"],
        "parents": sum(size > 0 for size in counts.values()) + background,
    }


def indexed_layout(label):
    """Return the independently expected plain order index and expanded counts."""
    table = "reservations" if label == "conventional" else "cohesive_reservations"
    return {
        "ddl": f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)",
        **expanded_counts(),
    }


def guard_limits(counts=COUNTS):
    """Count wire text, two Int32 values and two presence flags per small row."""
    _, expected = fixture({"small": counts["small"]})
    order = expected["small"][1]
    rows = order["reservations"]
    size = sum(
        sum(
            len(value.encode("utf-8"))
            for value in (order["id"], order["status"], row["id"], row["sku"])
        )
        + 2 * 4
        + 2
        for row in rows
    )
    return {
        "transaction": {"rows": len(rows), "bytes": size},
        "rejectedLimits": {"rows": len(rows) - 1, "bytes": size - 1},
    }
