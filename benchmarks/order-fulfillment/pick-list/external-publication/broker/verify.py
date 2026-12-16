"""Qualify real broker duplication and both subscribers using the inherited HTTP and workflow oracles."""

import argparse
import asyncio
from contextlib import AsyncExitStack, ExitStack
from importlib import import_module
import json
import gzip
import random
import subprocess
from pathlib import Path
import sys
from time import monotonic

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
prior = import_module("independent-consumers.verify")
line = prior.line_routing
from controlled.verify import (
    CONNECTION,
    NET,
    IMAGE,
    container,
    docker,
    hosts,
    port,
    wait_ready,
    wait_elastic,
)

BROKER = "docker.redpanda.com/redpandadata/redpanda@sha256:f8473678d20fef8f432c25238334ede220cd65db0cff2c8d5481989a11669970"
TOPIC = "warehouse-reservations"


async def scenario(
    src, idx, wf, http, base, elastic, broker, start, lines, id_col, snapshot
):
    """Fault the relay at acknowledged delivery; independently verify offsets, exact pages and review multiplicity."""
    (queue,) = await idx.fetch(
        "SELECT oid::regclass::text AS name FROM pg_class WHERE relkind='r' AND relname IN ('dirty','pick_dirty')"
    )

    async def pending():
        """Wait for the indexer's target acknowledgment after the subscriber reaches its fence."""
        return await idx.fetchval(f"SELECT EXISTS(SELECT FROM {queue['name']})")

    async def reached(db, n):
        """Wait for the subscriber to apply the ordered fence event."""

        async def seen():
            """Test for a committed consumer-side progress mark."""
            return await db.fetchval(
                "SELECT EXISTS(SELECT FROM warehouse_fence WHERE n=$1)", n
            )

        await prior.until(seen, f"broker-progress/{n}")

    async def mark(n, *dbs):
        """Append a grader-only progress marker after previously committed source changes."""
        await src.execute(
            "INSERT INTO warehouse_events(body) VALUES(jsonb_build_object('kind','fence','n',$1::int))",
            n,
        )
        for db in dbs:
            await reached(db, n)

    async def change(field, value):
        """Change one existing line via the external writer with no routing or delivery metadata."""
        if (
            await src.execute(
                f"UPDATE {lines} SET {field}=$1 WHERE {id_col}='moving'", value
            )
            != "UPDATE 1"
        ):
            raise RuntimeError("fixture/missing-line")

    async def reviews(wanted):
        """Compare the complete independent fulfillment work ledger, including repeated identical moves."""
        rows = await wf.fetch(
            "SELECT reservation_id,old_order,new_order FROM fulfillment_review ORDER BY sequence"
        )
        actual = [tuple(row) for row in rows]
        if actual != [("moving", a, b) for a, b in wanted]:
            raise AssertionError(f"workflow/effects: {actual}")
        return actual

    async def versions():
        """Read external document versions to detect even a rollback-triggered identical write."""
        out = {}
        for key in "ACU":
            async with http.get(f"{elastic}/pages/_doc/{key}") as response:
                response.raise_for_status()
                out[key] = (await response.json())["_version"]
        return out

    async def pages(name, ranks):
        """Use the inherited whole-page oracle and stable-generation/control checks."""
        summary = await line.observe(http, base, elastic, name, ranks, pending, initial)
        actual = {}
        for key, first in zip("ACU", ranks):
            async with http.get(f"{base}/locations/{key}/pick-list") as response:
                response.raise_for_status()
                actual[key] = await response.json()
            if actual[key] != line.expected(key, first):
                raise AssertionError(f"{name}/retained-page/{key}")
        snapshot.write(json.dumps(dict(phase=name, pages=actual)) + "\n")
        return summary

    for db in (wf, idx):

        async def ready():
            """Wait for the subscriber's database bootstrap before checking progress."""
            return await db.fetchval(
                "SELECT to_regclass('warehouse_fence') IS NOT NULL"
            )

        await prior.until(ready, "consumer startup", RuntimeError)
    initial = None
    initial = await pages("baseline", (1, 1, 1))
    await change("quantity", 2)
    await mark(1, idx, wf)
    result = dict(quantity=await pages("quantity", (2, 1, 1)))
    before = await versions()
    tx = src.transaction()
    await tx.start()
    await change("order_id", "C01")
    await tx.rollback()
    await mark(2, idx, wf)
    await pages("rollback", (2, 1, 1))
    await reviews([])
    if before != await versions():
        raise AssertionError("rollback/target-rewrite")
    async def replica_versions():
        """Read both stored revisions directly at fences, independently of the SDK writer."""
        query = """SELECT observation_version FROM cohesive_reservations
                   WHERE reservation_id='moving' AND partition_key='local'"""
        return {name: await db.fetchval(query) for name, db in (("indexing", idx), ("workflow", wf))}

    mapped = lines == "cohesive_reservations"
    if mapped:
        pre_duplicate = await replica_versions()
    await start("stop-workflow")

    async def drained():
        """Arm the fault only after the previous fence publication commits."""
        return not await src.fetchval(
            "SELECT EXISTS(SELECT FROM warehouse_events WHERE NOT published)"
        )

    await prior.until(drained, "relay/drain")
    await start("stop-relay")
    paused = await start("paused-relay")
    await change("order_id", "C01")

    async def acknowledged():
        """Observe the actual producer ack while its source transaction is still open."""
        return "ack-before-commit " in docker("logs", paused)

    await prior.until(acknowledged, "relay/ack")
    duplicate_id = docker("logs", paused).split("ack-before-commit ")[-1].split()[0]
    if (
        await src.fetchval(
            "SELECT published FROM warehouse_events WHERE event_id=$1::text::uuid",
            duplicate_id,
        )
        is not False
    ):
        raise AssertionError("relay/fault-position")
    docker("kill", paused)
    await start("relay")
    await mark(3, idx)
    result["workflowOffline"] = await pages("forward", (1, 2, 1))
    await reviews([])
    records = docker(
        "exec", broker, "rpk", "topic", "consume", TOPIC, "-o", ":end", "-f", "%k %o\\n"
    )
    offsets = [
        int(offset)
        for key, offset in (entry.split() for entry in records.splitlines())
        if key == duplicate_id
    ]
    if len(set(offsets)) < 2:
        raise AssertionError(f"broker/missing-redelivery: {offsets}")
    result["brokerDuplicate"] = dict(eventId=duplicate_id, offsets=offsets)
    await start("workflow")
    await reached(wf, 3)
    if mapped:
        after_duplicate = await replica_versions()
        if any(after_duplicate[name] != version + 1 for name, version in pre_duplicate.items()):
            raise AssertionError(f"broker/duplicate-version: {pre_duplicate} -> {after_duplicate}")
        result["storedVersions"] = dict(before=pre_duplicate, after=after_duplicate)
    forward, reverse = ("A01", "C01"), ("C01", "A01")
    await reviews([forward])
    await start("stop-indexing")
    await change("order_id", "A01")
    await mark(4, wf)
    await reviews([forward, reverse])
    result["indexOffline"] = await pages("index-offline", (1, 2, 1))
    await start("indexing")
    await reached(idx, 4)
    await pages("reverse", (2, 1, 1))
    await change("order_id", "C01")
    await mark(5, idx, wf)
    result["final"] = await pages("final", (1, 2, 1))
    result["reviews"] = await reviews([forward, reverse, forward])
    # Validate consumer-neutral event images from the broker itself. A rollback must leave
    # no record; identical logical moves separated by a reverse must keep distinct IDs.
    stream = docker(
        "exec",
        broker,
        "rpk",
        "topic",
        "consume",
        TOPIC,
        "-o",
        ":end",
        "-f",
        "%k %o %v\\n",
    )
    events = {}
    for entry in stream.splitlines():
        key, offset, payload = entry.split(" ", 2)
        event = json.loads(payload)
        if event["kind"] == "fence":
            continue
        if key in events and events[key] != event:
            raise AssertionError("broker/identity-payload-conflict")
        events[key] = event

    def image(order, quantity):
        """Construct the published business image independently of either physical schema."""
        return dict(id="moving", orderId=order, sku="extra", quantity=quantity)

    states = [
        image("A01", 1),
        image("A01", 2),
        image("C01", 2),
        image("A01", 2),
        image("C01", 2),
    ]
    expected = [
        dict(kind="line", before=a, after=b) for a, b in zip(states, states[1:])
    ]
    if list(events.values()) != expected or events.get(duplicate_id) != expected[1]:
        raise AssertionError("broker/committed-event-history")
    result["distinctLineEvents"] = len(events)

    # Start beyond the frozen scenario. Replay arbitrary old deliveries between
    # distinct new updates; an immediately repeated idempotent upsert could mask this bug.
    seed = 9701
    rng = random.Random(seed)
    keys = list(events)
    current = 2
    schedule = []
    for step in range(24):
        if step % 3 == 0:
            current = rng.choice([q for q in range(1, 9) if q != current])
            await change("quantity", current)
            schedule.append(["change", current])
        else:
            index = rng.randrange(len(keys))
            key = keys[index]
            subprocess.run(["docker", "exec", "-i", broker, "rpk", "topic", "produce", TOPIC,
                            "-k", key], input=json.dumps(events[key]) + "\n",
                           text=True, capture_output=True, check=True, timeout=20)
            schedule.append(["redeliver", index])
        await mark(100 + step, idx, wf)
        for group, db in (("indexing", idx), ("workflow", wf)):
            actual = await db.fetchrow(
                f"SELECT order_id,quantity FROM {lines} WHERE {id_col}='moving'")
            if actual is None or tuple(actual) != ("C01", current):
                raise AssertionError(f"fuzz/stale-image/{group}/{step}: {actual}")
    await reviews([forward, reverse, forward])
    if mapped:
        actual_versions = await replica_versions()
        # After the duplicate gate there were two more moves, followed by eight new quantities.
        if any(actual_versions[k] != after_duplicate[k] + 10 for k in after_duplicate):
            raise AssertionError(f"fuzz/duplicate-version: {actual_versions}")
    result["deliveryFuzz"] = dict(seed=seed, schedule=schedule, finalQuantity=current)
    return result


async def trial(arm, args, folder):
    """Hand a seeded, quiescent subscription snapshot to the broker consumers and run their recovery gates."""
    folder.mkdir(parents=True)
    with ExitStack() as stack:
        pg, original, dsn, original_port = stack.enter_context(
            hosts(
                args.hosts / arm / "published",
                folder,
                postgres_args=(
                    "-c",
                    "wal_level=logical",
                    "-c",
                    "max_replication_slots=20",
                ),
            )
        )
        network = pg.removesuffix("-pg")
        async with AsyncExitStack() as resources:
            http = await resources.enter_async_context(
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
            )
            await wait_ready(f"http://127.0.0.1:{original_port}", http)
            src = await asyncpg.connect(dsn)
            resources.push_async_callback(src.close)
            native = arm == "cohesive"
            lines, id_col = await line.seed(src, native)
            docker("stop", original)
            await prior.provision(
                pg, src, lines, id_col, "cohesive_orders" if native else "orders"
            )
            idx = await asyncpg.connect(dsn.replace("/orders", "/indexing"))
            wf = await asyncpg.connect(dsn.replace("/orders", "/workflow"))
            for db in (idx, wf):
                resources.push_async_callback(db.close)

                async def synced():
                    """Wait for the inherited initial table copies to become ready."""
                    return await db.fetchval(
                        "SELECT count(*)>0 AND bool_and(srsubstate='r') FROM pg_subscription_rel"
                    )

                await prior.until(synced, "initial copy", RuntimeError)
            await prior.toggle(wf, "workflow", False)
            await prior.toggle(idx, "indexing", False)
            # Non-reservation index inputs keep their existing CDC path. Source mutations
            # in this fixture begin after capture installation and the reservation cutover.
            await idx.execute(
                "ALTER SUBSCRIPTION indexing SET PUBLICATION index_inputs WITH (refresh=false)"
            )
            docker("cp", str(HERE / "capture.sql"), f"{pg}:/tmp/capture.sql")
            docker(
                "exec",
                pg,
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "postgres",
                "-d",
                "orders",
                "-v",
                f"lines={lines}",
                "-v",
                f"line_id={id_col}",
                "-f",
                "/tmp/capture.sql",
            )
            broker = stack.enter_context(
                container(
                    network,
                    "--network-alias",
                    "broker",
                    BROKER,
                    "redpanda",
                    "start",
                    "--mode",
                    "dev-container",
                    "--smp",
                    "1",
                    "--memory",
                    "768M",
                    "--kafka-addr",
                    "0.0.0.0:9092",
                    "--advertise-kafka-addr",
                    "broker:9092",
                )
            )
            end = monotonic() + 30
            while True:
                try:
                    docker(
                        "exec",
                        broker,
                        "rpk",
                        "topic",
                        "create",
                        TOPIC,
                        "-p",
                        "1",
                        "-r",
                        "1",
                    )
                    break
                except Exception:
                    if monotonic() >= end:
                        raise
                    await asyncio.sleep(0.2)
            es = stack.enter_context(
                container(
                    network,
                    "--network-alias",
                    "elastic",
                    "-p",
                    "127.0.0.1::9200",
                    "-e",
                    "discovery.type=single-node",
                    "-e",
                    "xpack.security.enabled=false",
                    "-e",
                    "ES_JAVA_OPTS=-Xms1g -Xmx1g",
                    IMAGE,
                )
            )
            elastic = f'http://127.0.0.1:{port(es,"9200")}'
            await wait_elastic(http, elastic)
            common = (
                "-v",
                f"{args.binaries/arm}:/app:ro",
                "-e",
                "ElasticUrl=http://elastic:9200",
                "-e",
                CONNECTION.replace("Database=orders", "Database=indexing"),
            )
            with container(
                network,
                *common,
                "-e",
                "PageIndex=pages-g1",
                NET,
                "dotnet",
                "/app/Pages.dll",
                "--publish",
            ) as boot:
                if docker("wait", boot) != "0":
                    raise RuntimeError(docker("logs", boot))
            worker = stack.enter_context(
                container(
                    network,
                    *common,
                    "-p",
                    "127.0.0.1::8080",
                    "-e",
                    "PageIndex=pages",
                    "-e",
                    "IndexWorker=true",
                    "-e",
                    "IndexReplicatedWrites=true",
                    NET,
                    "dotnet",
                    "/app/Pages.dll",
                )
            )
            base = f'http://127.0.0.1:{port(worker,"8080")}'
            await wait_ready(base, http)
            await prior.toggle(idx, "indexing", True)
            workers = {}

            async def start(role):
                """Start a replacement process or stop an independent relay/consumer at a scenario barrier."""
                if role.startswith("stop-"):
                    docker("kill", workers[role[5:]])
                    return
                paused = role == "paused-relay"
                mode = "relay" if paused else role
                database = "orders" if mode == "relay" else mode
                instance = stack.enter_context(
                    container(
                        network,
                        "-v",
                        f"{args.delivery / arm}:/app:ro",
                        "-e",
                        f"Database=Host=db;Database={database};Username=postgres;Password=fixture",
                        "-e",
                        "Broker=broker:9092",
                        "-e",
                        f"Topic={TOPIC}",
                        "-e",
                        f"Condition={arm}",
                        "-e",
                        f"TestPauseAfterAck={str(paused).lower()}",
                        NET,
                        "dotnet",
                        "/app/Delivery.dll",
                        mode,
                    )
                )
                workers[role] = instance
                return instance

            for role in ("relay", "workflow", "indexing"):
                await start(role)
            try:
                with gzip.open(folder / "pages.jsonl.gz", "wt") as snapshot:
                    return await scenario(
                        src,
                        idx,
                        wf,
                        http,
                        base,
                        elastic,
                        broker,
                        start,
                        lines,
                        id_col,
                        snapshot,
                    )
            finally:
                for role, instance in workers.items():
                    (folder / f"{role}.log").write_text(
                        docker("logs", "--tail", "30", instance)
                    )


async def main(args):
    """Retain passing evidence per condition and classify named failures separately from infrastructure."""
    args.output.mkdir(parents=True)
    results = {}
    for arm in ("ef", "cohesive"):
        try:
            results[arm] = await trial(arm, args, args.output / arm)
        except Exception as error:
            category = (
                "behavior" if isinstance(error, AssertionError) else "infrastructure"
            )
            (args.output / "failure.json").write_text(
                json.dumps(dict(arm=arm, category=category, detail=str(error)))
            )
            raise
        (args.output / "results.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("hosts", "binaries", "delivery", "output"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    asyncio.run(main(parser.parse_args()))
