"""Qualify initial Elasticsearch publication and cold reads with the source disconnected."""
import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import sys

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1]
sys.path[:0] = [str(PILOT), str(PILOT / 'replay')]
from fixture import NET, docker, hosts, port, seed
from reader_plan import wait_ready
from workload import digest, fixture, page

from page_runtime import IMAGE, container, wait_elastic


async def get_count(client, url):
    """Read the index-level counter for Elasticsearch document lookups."""
    async with client.get(url + '/pages/_stats/get') as response:
        response.raise_for_status()
        return (await response.json())['_all']['primaries']['get']['total']


async def trial(host, binaries, arm, scale, folder):
    """Seed and publish, disconnect the source, and grade real cold reads and dependency loss."""
    folder.mkdir(parents=True)
    orders, stocks = fixture()
    expected = {loc: digest(page(orders, stocks, loc)) for loc in
                sorted({o.location for o in orders.values()} | {'unknown'})}
    with hosts(host / 'published', folder) as (pg, original, dsn, app_port):
        network = pg.removesuffix('-pg')
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as client:
            await wait_ready(f'http://127.0.0.1:{app_port}', client)
            db = await asyncpg.connect(dsn)
            try:
                await seed(db, arm, scale)
                if await db.fetchval('SELECT count(*) FROM pick_orders') != scale:
                    raise RuntimeError('Incomplete source fixture')
            finally:
                await db.close()
            docker('stop', original)
            with container(network, '--network-alias', 'elastic', '-p', '127.0.0.1::9200',
                           '-e', 'discovery.type=single-node', '-e', 'xpack.security.enabled=false',
                           '-e', 'ES_JAVA_OPTS=-Xms1g -Xmx1g', IMAGE) as elastic:
                url = f'http://127.0.0.1:{port(elastic, "9200")}'
                await wait_elastic(client, url)
                args = ['-v', f'{binaries}:/app:ro', '-e', 'ElasticUrl=http://elastic:9200',
                        '-e', 'PageIndex=pages']
                with container(network, *args, '-e',
                               'ConnectionStrings__Orders=Host=db;Database=orders;Username=postgres;Password=fixture',
                               NET, 'dotnet', '/app/Pages.dll', '--publish') as publisher:
                    if docker('wait', publisher).strip() != '0':
                        raise RuntimeError(docker('logs', '--tail', '60', publisher))
                docker('stop', pg)
                before = await get_count(client, url)
                reader_args = [*args, '-p', '127.0.0.1::8080', NET, 'dotnet', '/app/Pages.dll']
                observed = {}
                with container(network, *reader_args) as reader:
                    base = f'http://127.0.0.1:{port(reader, "8080")}'
                    await wait_ready(base, client)
                    for loc in expected:
                        async with client.get(f'{base}/locations/{loc}/pick-list') as response:
                            if response.status != 200:
                                raise AssertionError(f'cold-read/{loc}: HTTP {response.status}')
                            observed[loc] = digest(await response.json())
                            if observed[loc] != expected[loc]:
                                raise AssertionError(f'cold-read/{loc}: ordered page differs')
                lookups = await get_count(client, url) - before
                if lookups != len(observed):
                    raise AssertionError(f'external-read: expected {len(observed)} target GETs, saw {lookups}')
                docker('stop', elastic)
                with container(network, *reader_args) as reader:
                    base = f'http://127.0.0.1:{port(reader, "8080")}'
                    await wait_ready(base, client)
                    async with client.get(f'{base}/locations/L00/pick-list') as response:
                        outage = response.status
                        if outage < 500:
                            raise AssertionError(f'both-stores-offline: HTTP {outage}')
                # A source-only reader would incorrectly succeed when only Elasticsearch is down.
                docker('start', pg)
                # Docker may assign a new host port when the stopped database restarts.
                restored_dsn = f'postgres://postgres:fixture@127.0.0.1:{port(pg, "5432")}/orders'
                ready = False
                for _ in range(80):
                    try:
                        db = await asyncpg.connect(restored_dsn, timeout=2)
                    except (OSError, asyncpg.PostgresConnectionError, asyncpg.CannotConnectNowError):
                        await asyncio.sleep(.25)
                        continue
                    try:
                        ready = await db.fetchval('SELECT count(*) FROM pick_orders') == scale
                    finally:
                        await db.close()
                    break
                if not ready:
                    raise RuntimeError('Source restoration deadline')
                fallback_args = [*args, '-e',
                                 'ConnectionStrings__Orders=Host=db;Database=orders;Username=postgres;Password=fixture',
                                 '-p', '127.0.0.1::8080', NET, 'dotnet', '/app/Pages.dll']
                with container(network, *fallback_args) as reader:
                    base = f'http://127.0.0.1:{port(reader, "8080")}'
                    await wait_ready(base, client)
                    async with client.get(f'{base}/locations/L00/pick-list') as response:
                        source_only = response.status
                        if source_only < 500:
                            raise AssertionError(f'source-fallback: HTTP {source_only}')
    return dict(pages=observed, targetGets=lookups, bothStoresOffline=outage,
                onlyElasticsearchOffline=source_only)


async def run(build, output):
    """Build each candidate once and retain separate setup and behavioral failure evidence."""
    output.mkdir(parents=True)
    results = {}
    for arm in ('ef', 'cohesive'):
        host = build / arm
        binaries = output / ('published-' + arm)
        subprocess.run(['dotnet', 'publish', str(HERE / arm / 'Pages.csproj'), '-c', 'Release',
                        '-p:HostSource=' + str(host / 'src/Fulfillment.Application'),
                        '--configfile', str(host / 'NuGet.config'), '-o', str(binaries)], check=True)
    for scale, arms in [(100000, ('ef', 'cohesive')), (1000000, ('cohesive', 'ef'))]:
        for arm in arms:
            key = f'{scale}-{arm}'
            try:
                results[key] = await trial(build / arm, output / ('published-' + arm),
                                           arm, scale, output / key)
            except Exception as error:
                failure = dict(trial=key, category='behavior' if isinstance(error, AssertionError)
                               else 'infrastructure', detail=str(error))
                (output / 'failure.json').write_text(json.dumps(failure, indent=2))
                raise
            print(key, 'passed', flush=True)
            (output / 'results.json').write_text(json.dumps(results, sort_keys=True, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.build.resolve(), args.output.resolve()))
