"""Qualify transactional line-to-location routing against the pinned three-page fixture."""
import argparse
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
import sys
from time import monotonic

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from controlled.verify import CONNECTION, IMAGE, NET, alias_target, container, docker, hosts, port, wait_elastic, wait_ready


def expected(key, first):
    """Return the fifty ordered rows specified by the protocol's inclusive start."""
    return [dict(orderId=f'{key}{n:02}', priority=52-n) for n in range(first, first+50)]


async def seed(db, native):
    """Load the same facts through each schema and return the mutable line's table and id column."""
    prefix = 'cohesive_' if native else ''
    extra = ('partition_key', 'observation_version') if native else ()
    suffix = ('local', 0) if native else ()
    line_id = 'reservation_id' if native else 'id'
    ids = [(key, n, f'{key}{n:02}') for key in 'ACU' for n in range(1, 52)]
    async with db.transaction():
        await db.copy_records_to_table(prefix+'orders',
            columns=(('order_id' if native else 'id'), 'status', 'location', 'priority', 'warehouse_status', 'held')+extra,
            records=[(order, 'Submitted', key, 52-n, 'Packed', False)+suffix for key, n, order in ids])
        await db.copy_records_to_table(prefix+'inventory', columns=('sku', 'available')+extra,
            records=[(sku, 0)+suffix for sku in ('base', 'extra')])
        await db.copy_records_to_table(prefix+'reservations', columns=(line_id, 'order_id', 'sku', 'quantity')+extra,
            records=[(order, order, 'base', 1)+suffix for _, _, order in ids]+[('moving', 'A01', 'extra', 1)+suffix])
        await db.copy_records_to_table('pick_stock', columns=('location', 'sku', 'units'),
            records=[(loc, 'base', 1) for loc in 'ACU']+[(loc, 'extra', 1) for loc in 'AC'])
    return prefix+'reservations', line_id


async def observe(http, base, elastic, phase, starts, pending, baseline=None):
    """Require simultaneous agreement on three full pages and stable target identity and control version."""
    deadline = monotonic()+30
    while True:
        missing = []
        for key, first in zip('ACU', starts):
            async with http.get(f'{base}/locations/{key}/pick-list') as response:
                response.raise_for_status()
                if await response.json() != expected(key, first):
                    missing.append(key)
        # Dirty entries stay visible until target acknowledgment and transaction commit.
        if not missing and not await pending():
            break
        if monotonic() >= deadline:
            checks = {'A': 'old-parent', 'C': 'new-parent', 'U': 'unrelated-page'}
            raise AssertionError(f'{phase}: '+(', '.join(checks[key] for key in missing) or 'queue-drain'))
        await asyncio.sleep(.1)
    active = await alias_target(http, elastic)
    async with http.get(f'{elastic}/{active}/_doc/U') as response:
        response.raise_for_status()
        version = (await response.json())['_version']
    if baseline and active != baseline['active']:
        raise AssertionError(f'{phase}: active-generation')
    if baseline and version != baseline['uVersion']:
        raise AssertionError(f'{phase}: unrelated-write')
    return dict(active=active, uVersion=version, firstRanks=dict(zip('ACU', starts)), rowsCompared=150)


async def trial(arm, host, binary, folder):
    """Run the online change and offline reassignment on fresh PostgreSQL and Elasticsearch instances."""
    folder.mkdir(parents=True)
    with ExitStack() as stack:
        pg, original, dsn, original_port = stack.enter_context(hosts(host/'published', folder))
        network = pg.removesuffix('-pg')
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
            await wait_ready(f'http://127.0.0.1:{original_port}', http)
            db = await asyncpg.connect(dsn)
            try:
                table, id_col = await seed(db, arm == 'cohesive')
                docker('stop', original)
                es = stack.enter_context(container(network, '--network-alias', 'elastic', '-p', '127.0.0.1::9200',
                    '-e', 'discovery.type=single-node', '-e', 'xpack.security.enabled=false',
                    '-e', 'ES_JAVA_OPTS=-Xms1g -Xmx1g', IMAGE))
                elastic = f'http://127.0.0.1:{port(es, "9200")}'
                await wait_elastic(http, elastic)
                common = ('-v', f'{binary}:/app:ro', '-e', 'ElasticUrl=http://elastic:9200', '-e', CONNECTION)
                with container(network, *common, '-e', 'PageIndex=pages-g1', NET, 'dotnet', '/app/Pages.dll', '--publish') as boot:
                    if docker('wait', boot) != '0':
                        raise RuntimeError(docker('logs', boot))
                worker = stack.enter_context(container(network, *common, '-p', '127.0.0.1::8080', '-e',
                    'PageIndex=pages', '-e', 'IndexWorker=true', NET, 'dotnet', '/app/Pages.dll'))
                try:
                    async def ready():
                        """Rediscover the bound port after a restart and wait for a serving reader."""
                        base = f'http://127.0.0.1:{port(worker, "8080")}'
                        await wait_ready(base, http)
                        return base
                    base = await ready()
                    # Each database is fresh and contains exactly one index. Inspect only the
                    # completion barrier here. Expected rows and observed writes come from outside it.
                    queue, = await db.fetch("""SELECT oid::regclass::text AS name FROM pg_class
                        WHERE relkind='r' AND relname=$1""", 'dirty' if arm == 'cohesive' else 'pick_dirty')

                    async def pending():
                        """Wait for any already-scheduled unrelated write before comparing U's version."""
                        return await db.fetchval(f"SELECT EXISTS(SELECT FROM {queue['name']})")

                    initial = await observe(http, base, elastic, 'baseline', (1,1,1), pending)
                    if await db.execute(f"UPDATE {table} SET quantity=2 WHERE {id_col}='moving'") != 'UPDATE 1':
                        raise RuntimeError('Missing line before quantity change')
                    online = await observe(http, base, elastic, 'quantity', (2,1,1), pending, initial)
                    docker('kill', worker)
                    if await db.execute(f"UPDATE {table} SET order_id='C01' WHERE {id_col}='moving'") != 'UPDATE 1':
                        raise RuntimeError('Missing line at reassignment')
                    docker('start', worker)
                    moved = await observe(http, await ready(), elastic, 'move', (1,2,1), pending, initial)
                    return dict(baseline=initial, online=online, restarted=moved)
                finally:
                    (folder/'worker.log').write_text(docker('logs', '--tail', '80', worker))
            finally:
                await db.close()


async def main(args):
    """Persist passing observations per condition and distinguish setup failures from grading failures."""
    args.output.mkdir(parents=True)
    results = {}
    for arm in ('ef', 'cohesive'):
        try:
            results[arm] = await trial(arm, args.hosts/arm, args.binaries/arm, args.output/arm)
        except Exception as error:
            category = 'behavior' if isinstance(error, AssertionError) else 'infrastructure'
            (args.output/'failure.json').write_text(json.dumps(dict(arm=arm, category=category, detail=str(error))))
            raise
        (args.output/'results.json').write_text(json.dumps(results, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hosts', 'binaries', 'output'):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    asyncio.run(main(parser.parse_args()))
