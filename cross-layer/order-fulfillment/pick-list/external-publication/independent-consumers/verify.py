"""Qualify independent application of committed reservation changes using the frozen A/C/U oracle."""
import argparse
import asyncio
from contextlib import AsyncExitStack, ExitStack
import json
from importlib import import_module
from pathlib import Path
import sys
from time import monotonic

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
line_routing = import_module('line-routing.verify')
from controlled.verify import CONNECTION, NET, IMAGE, container, docker, hosts, port, wait_ready, wait_elastic


async def until(predicate, assertion, failure=AssertionError):
    """Poll an asynchronous predicate and name the observation that missed its deadline."""
    end = monotonic() + 30
    while not await predicate():
        if monotonic() >= end:
            raise failure(assertion)
        await asyncio.sleep(.1)


def install(pg, database, script, **variables):
    """Apply a checked-in deployment script through psql, failing setup on any SQL error."""
    docker('cp', str(HERE/script), f'{pg}:/tmp/{script}')
    arguments = [arg for k, v in variables.items() for arg in ('-v', f'{k}={v}')]
    docker('exec', pg, 'psql', '-X', '-U', 'postgres', '-d', database, '-v', 'ON_ERROR_STOP=1',
           *arguments, '-f', f'/tmp/{script}')


async def provision(pg, source, lines, line_id, orders):
    """Prepare isolated subscribers with the inherited schema and a test-only committed progress marker."""
    await source.execute('CREATE TABLE grading_fence(n integer PRIMARY KEY)')
    docker('exec', pg, 'pg_dump', '-U', 'postgres', '-s', '-d', 'orders', '-f', '/tmp/inherited.sql')
    for name in ('indexing', 'workflow'):
        await source.execute(f'CREATE DATABASE {name}')
        docker('exec', pg, 'psql', '-U', 'postgres', '-d', name, '-v', 'ON_ERROR_STOP=1', '-f', '/tmp/inherited.sql')
    install(pg, 'orders', 'publications.sql', lines=lines, orders=orders)
    await source.execute('ALTER PUBLICATION line_changes ADD TABLE grading_fence')
    install(pg, 'workflow', 'reviews.sql', lines=lines, line_id=line_id)
    for name, publications in [('workflow', 'line_changes'), ('indexing', 'line_changes,index_inputs')]:
        await source.execute("SELECT pg_create_logical_replication_slot($1,'pgoutput')", name)
        install(pg, name, 'subscribe.sql', subscriber=name, publications=publications,
                source_dsn='host=db dbname=orders user=postgres password=fixture')


async def toggle(db, name, enabled):
    """Stop or resume a subscription. Confirm the apply worker exited before testing downtime."""
    await db.execute(f"ALTER SUBSCRIPTION {name} {'ENABLE' if enabled else 'DISABLE'}")
    if not enabled:
        async def stopped():
            """Return true once no apply worker for this subscription remains."""
            return not await db.fetchval('SELECT EXISTS(SELECT FROM pg_stat_subscription WHERE subname=$1 AND pid IS NOT NULL)', name)
        await until(stopped, f'{name}/stop')


async def scenario(src, idx, wf, http, base, elastic, lines, line_id):
    """Perform direct commits, rollbacks and independent outages, then exercise retained-position replay."""
    queue, = await idx.fetch("SELECT oid::regclass::text AS name FROM pg_class WHERE relkind='r' AND relname IN ('dirty','pick_dirty')")
    async def pending():
        """Use the durable queue only as a drain barrier after replication reaches the designated commit."""
        return await idx.fetchval(f"SELECT EXISTS(SELECT FROM {queue['name']})")

    async def mark(n, *subscribers):
        """A marker after a writer transaction establishes that each live subscriber passed that transaction."""
        await src.execute('INSERT INTO grading_fence VALUES($1)', n)
        for db in subscribers:
            await reached(db, n)

    async def reached(db, n):
        """Wait for the committed source marker on one subscriber."""
        async def present():
            """Check subscriber state without reading candidate-produced expectations."""
            return await db.fetchval('SELECT EXISTS(SELECT FROM grading_fence WHERE n=$1)', n)
        await until(present, f'consumer-progress/{n}')

    async def change(column, value):
        """Issue the external writer's ordinary single-row SQL update, with no routing information."""
        result = await src.execute(f"UPDATE {lines} SET {column}=$1 WHERE {line_id}='moving'", value)
        if result != 'UPDATE 1':
            raise RuntimeError('fixture/missing-moving-line')

    async def reviews(wanted):
        """Check all visible business effects, including multiplicity and order of repeated moves."""
        rows = await wf.fetch('SELECT reservation_id,old_order,new_order FROM fulfillment_review ORDER BY sequence')
        observed = [tuple(row) for row in rows]
        if observed != [('moving', old, new) for old, new in wanted]:
            raise AssertionError(f'workflow/effects: {observed}')
        return observed

    async def versions():
        """Read target versions to distinguish a rolled-back write from an idempotent rewrite."""
        result = {}
        for key in 'ACU':
            async with http.get(f'{elastic}/pages/_doc/{key}') as reply:
                reply.raise_for_status()
                result[key] = (await reply.json())['_version']
        return result

    evidence = {}
    initial = await line_routing.observe(http, base, elastic, 'baseline', (1,1,1), pending)
    await change('quantity', 2)
    await mark(1, idx, wf)
    evidence['quantity'] = await line_routing.observe(http, base, elastic, 'quantity', (2,1,1), pending, initial)
    await reviews([])
    before = await versions()
    transaction = src.transaction()
    await transaction.start()
    await change('order_id', 'C01')
    await transaction.rollback()
    await mark(2, idx, wf)
    await line_routing.observe(http, base, elastic, 'rollback', (2,1,1), pending, initial)
    await reviews([])
    if before != await versions():
        raise AssertionError('rollback/target-write')
    evidence['rollbackVersions'] = before

    # Keep an extra source slot at an older position. The consumer later reconnects to it
    # with its durable origin intact, exercising PostgreSQL's replay suppression.
    stale = await src.fetchval("SELECT lsn::text FROM pg_create_logical_replication_slot('workflow_retry','pgoutput')")
    await toggle(wf, 'workflow', False)
    await change('order_id', 'C01')
    await mark(3, idx)
    evidence['workflowOffline'] = await line_routing.observe(http, base, elastic, 'workflow-offline', (1,2,1), pending, initial)
    await reviews([])
    await toggle(wf, 'workflow', True)
    await reached(wf, 3)
    forward = ('A01', 'C01')
    reverse = ('C01', 'A01')
    await reviews([forward])

    await toggle(idx, 'indexing', False)
    await change('order_id', 'A01')
    await mark(4, wf)
    await reviews([forward, reverse])
    evidence['indexOffline'] = await line_routing.observe(http, base, elastic, 'index-offline', (1,2,1), pending, initial)
    await toggle(idx, 'indexing', True)
    await reached(idx, 4)
    evidence['indexRecovered'] = await line_routing.observe(http, base, elastic, 'index-recovered', (2,1,1), pending, initial)

    await toggle(wf, 'workflow', False)
    applied = await wf.fetchval("SELECT remote_lsn::text FROM pg_replication_origin_status "
                                "WHERE external_id=(SELECT 'pg_'||oid FROM pg_subscription WHERE subname='workflow' "
                                "AND subdbid=(SELECT oid FROM pg_database WHERE datname=current_database()))")
    if not await src.fetchval('SELECT $1::text::pg_lsn < $2::text::pg_lsn', stale, applied):
        raise RuntimeError('Replay control needs a source slot behind the subscriber')
    await wf.execute("ALTER SUBSCRIPTION workflow SET (slot_name='workflow_retry')")
    await toggle(wf, 'workflow', True)
    await change('order_id', 'C01')
    await mark(5, wf, idx)
    evidence['replay'] = dict(retainedSlotPosition=stale, previouslyApplied=applied,
                              effects=await reviews([forward, reverse, forward]))
    evidence['final'] = await line_routing.observe(http, base, elastic, 'final', (1,2,1), pending, initial)
    return evidence


async def trial(arm, hosts_root, binaries, folder):
    """Run the actual inherited HTTP host against independent PostgreSQL subscribers and Elasticsearch."""
    folder.mkdir(parents=True)
    with ExitStack() as stack:
        pg, original, dsn, original_port = stack.enter_context(hosts(hosts_root/arm/'published', folder,
            postgres_args=('-c', 'wal_level=logical', '-c', 'max_replication_slots=20')))
        network = pg.removesuffix('-pg')
        async with AsyncExitStack() as resources:
            http = await resources.enter_async_context(aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)))
            await wait_ready(f'http://127.0.0.1:{original_port}', http)
            src = await asyncpg.connect(dsn)
            resources.push_async_callback(src.close)
            native = arm == 'cohesive'
            lines, line_id = await line_routing.seed(src, native)
            docker('stop', original)
            await provision(pg, src, lines, line_id, 'cohesive_orders' if native else 'orders')
            idx = await asyncpg.connect(dsn.replace('/orders','/indexing'))
            wf = await asyncpg.connect(dsn.replace('/orders','/workflow'))
            for db in (idx, wf):
                resources.push_async_callback(db.close)
                async def synced():
                    """Start serving only after all initial relation copies have joined the apply stream."""
                    return await db.fetchval("SELECT count(*)>0 AND bool_and(srsubstate='r') FROM pg_subscription_rel")
                await until(synced, 'initial-copy', RuntimeError)
            # Hold apply at the completed copy while initial pages and replica triggers are installed.
            await toggle(idx, 'indexing', False)
            es = stack.enter_context(container(network, '--network-alias', 'elastic', '-p', '127.0.0.1::9200',
                '-e','discovery.type=single-node','-e','xpack.security.enabled=false',
                '-e','ES_JAVA_OPTS=-Xms1g -Xmx1g', IMAGE))
            elastic = f'http://127.0.0.1:{port(es,"9200")}'
            await wait_elastic(http, elastic)
            common = ('-v', f'{binaries/arm}:/app:ro', '-e', 'ElasticUrl=http://elastic:9200', '-e',
                      CONNECTION.replace('Database=orders','Database=indexing'))
            with container(network,*common,'-e','PageIndex=pages-g1',NET,'dotnet','/app/Pages.dll','--publish') as boot:
                if docker('wait', boot) != '0':
                    raise RuntimeError(docker('logs', boot))
            worker = stack.enter_context(container(network,*common,'-p','127.0.0.1::8080','-e','PageIndex=pages',
                '-e','IndexWorker=true', NET,'dotnet','/app/Pages.dll'))
            base = f'http://127.0.0.1:{port(worker,"8080")}'
            await wait_ready(base, http)
            if native:
                install(pg, 'indexing', 'index-replica.sql', lines=lines)
            # Normal application restart must preserve replica-trigger enrollment.
            docker('restart', worker)
            base = f'http://127.0.0.1:{port(worker,"8080")}'
            await wait_ready(base, http)
            await toggle(idx, 'indexing', True)
            return await scenario(src, idx, wf, http, base, elastic, lines, line_id)


async def main(args):
    """Write passing evidence per arm and preserve the category and detail of any failure."""
    args.output.mkdir(parents=True)
    results = {}
    for arm in ('ef','cohesive'):
        try:
            results[arm] = await trial(arm, args.hosts, args.binaries, args.output/arm)
        except Exception as error:
            category = 'behavior' if isinstance(error, AssertionError) else 'infrastructure'
            (args.output/'failure.json').write_text(json.dumps(dict(arm=arm, category=category, detail=str(error))))
            raise
        (args.output/'results.json').write_text(json.dumps(results, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hosts','binaries','output'):
        parser.add_argument(name,type=lambda path: Path(path).resolve())
    asyncio.run(main(parser.parse_args()))
