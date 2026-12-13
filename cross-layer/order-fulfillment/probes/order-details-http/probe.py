"""Compare serialized Order Details reads with one isolated PostgreSQL instance per host."""

import http.client
import json
import os
import random
import selectors
import subprocess
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, kestrel_url, run

AUTO_PREPARE_MIN_USAGES = 12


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


@contextmanager
def database(output, engine):
    """Start the pinned Docker image or the explicitly selected disposable PGlite server."""
    if engine == "native":
        with verification_run(output / "postgres", "order-details", ()) as db:
            yield (
                (
                    f"Host=127.0.0.1;Port={db.port};Username=postgres;Database=postgres;"
                    "Password=fixture-only;Maximum Pool Size=1"
                ),
                None,
                db.image_id,
                db.container,
            )
        return
    with (output / "pg.log").open("w") as log:
        pg = subprocess.Popen(
            ["node", Path(__file__).with_name("postgres.mjs")],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        )
        try:
            meta = control(pg)
            port = meta["address"].split(":")[-1]
            connection = (
                f"Host=127.0.0.1;Port={port};Username=postgres;Database=postgres;"
                "GSS Encryption Mode=Disable;SSL Mode=Disable;Maximum Pool Size=1"
            )
            yield connection, pg, meta["version"], None
        finally:
            if pg.poll() is None:
                pg.terminate()
                pg.wait(10)


@contextmanager
def application(
    folder, output, seed, engine, prepare, *, setup=None, trace_samples=False
):
    """Use the application's seeder, then serve its unchanged endpoints on loopback."""
    output.mkdir()
    dll = (
        folder
        / "src/Fulfillment.Application/bin/Release/net10.0/Fulfillment.Application.dll"
    )
    with database(output, engine) as (connection, pg, version, container):
        env = dict(
            os.environ,
            ConnectionStrings__Orders=connection,
            ASPNETCORE_ENVIRONMENT="Production",
            DOTNET_HOSTBUILDER__RELOADCONFIGONCHANGE="false",
            DOTNET_USE_POLLING_FILE_WATCHER="1",
            Logging__LogLevel__Default="Warning",
        )
        env["Logging__LogLevel__Microsoft.Hosting.Lifetime"] = "Information"
        with (output / "seed.log").open("w") as seedlog:
            run(
                "dotnet",
                dll,
                "--seed",
                seed,
                cwd=folder,
                env=dict(env, FULFILLMENT_SETUP="1"),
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
                DOTNET_EventPipeConfig="Microsoft-DotNETCore-SampleProfiler:0x0:4,Microsoft-Windows-DotNETRuntime:0x10:4,ReaderProbe:0xffffffffffffffff:5",
            )
        if prepare:
            env["ConnectionStrings__Orders"] += (
                f";Max Auto Prepare=32;Auto Prepare Min Usages={AUTO_PREPARE_MIN_USAGES}"
            )
        with host(
            ["dotnet", dll, "--urls", "http://127.0.0.1:0"], folder, output, env
        ) as proc:
            url = urlsplit(kestrel_url(proc, output / "host.log", 0))
            conn = http.client.HTTPConnection(url.hostname, url.port, timeout=20)
            try:
                yield conn, pg, version
            finally:
                conn.close()


def request(conn, key):
    """Read one entire response over a persistent HTTP/1.1 connection."""
    conn.request("GET", f"/orders/{key}/details")
    response = conn.getresponse()
    return response.status, response.read()
