"""Exercise independent workload, pause, recovery, and promotion gates on both live indexers."""
import argparse
import asyncio
from contextlib import ExitStack
import gzip
import json
import math
from pathlib import Path
import sys
from time import monotonic

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1]
sys.path[:0] = [str(HERE.parent / 'pages'), str(PILOT), str(PILOT / 'replay')]
from fixture import NET, docker, hosts, port, seed
from page_runtime import IMAGE, container, wait_elastic
from reader_plan import wait_ready
from workload import digest, fixture, page

EXTRA = 1024
WINDOW = 6
CONNECTION = 'ConnectionStrings__Orders=Host=db;Database=orders;Username=postgres;Password=fixture'


async def extra_facts(db, arm):
    """Populate additional independently identifiable one-order pages in the native source schema."""
    native = arm == 'cohesive'
    prefix = 'cohesive_' if native else ''
    extra = ('partition_key', 'observation_version') if native else ()
    suffix = ('local', 0) if native else ()
    keys = [f'B{i:04}' for i in range(EXTRA)]
    async with db.transaction():
        await db.copy_records_to_table(prefix + 'orders',
            columns=(('order_id' if native else 'id'), 'status', 'location', 'priority', 'warehouse_status', 'held') + extra,
            records=[(k, 'Submitted', k, 1, 'Packed', False) + suffix for k in keys])
        await db.copy_records_to_table(prefix + 'inventory', columns=('sku', 'available') + extra,
                                       records=[('bulk', 0) + suffix])
        await db.copy_records_to_table(prefix + 'reservations',
            columns=(('reservation_id' if native else 'id'), 'order_id', 'sku', 'quantity') + extra,
            records=[(k, k, 'bulk', 1) + suffix for k in keys])
        await db.copy_records_to_table('pick_stock', columns=('location', 'sku', 'units'),
                                       records=[(k, 'bulk', 1) for k in keys])
    await db.execute('ANALYZE')


async def get_page(http, base, key):
    """Hash an actual ordered API response and distinguish transport and contract failures."""
    async with http.get(f'{base}/locations/{key}/pick-list') as response:
        if response.status != 200:
            raise AssertionError(f'page/{key}: HTTP {response.status}')
        return digest(await response.json())


async def control(http, base, method, rate):
    """Wait for a successful operating-point acknowledgment before sampling progress."""
    async with http.request(method, f'{base}/backfill/{rate}') as response:
        if response.status not in (202, 204):
            raise AssertionError(f'control/{rate}: HTTP {response.status}')


async def progress(http, base):
    """Read the common operator status contract without coupling the verifier to checkpoint storage."""
    async with http.get(base + '/backfill') as response:
        response.raise_for_status()
        return await response.json()


async def stream(count, hz, action):
    """Schedule every request against absolute deadlines, including time spent completing earlier requests."""
    start = monotonic()
    pending = []
    for i in range(count):
        deadline = start + i / hz
        await asyncio.sleep(max(0, deadline - monotonic()))
        pending.append(asyncio.create_task(action(i, deadline)))
    return await asyncio.gather(*pending)


def p99(values):
    """Return nearest-rank p99 in milliseconds."""
    return round(sorted(values)[math.ceil(.99 * len(values)) - 1] * 1000, 2)


async def window(http, base, pool, gold, offset, rate, duration, draining, raw):
    """Measure both live-path latencies and shadow throughput over the same scheduled interval."""
    initial = await progress(http, base)
    start = monotonic()

    commit_ms = [None] * (duration * 10)

    async def write(i, deadline):
        """Commit one effective toggle then poll its exact oracle page until visibility or deadline."""
        tick = offset + i
        loc = f'L{tick % 32:02}'
        blocked = tick // 32 % 2 == 0
        ack = await pool.execute("UPDATE pick_stock SET quarantined=$2 WHERE location=$1 AND sku='shared'", loc, blocked)
        if ack != 'UPDATE 1':
            raise RuntimeError(f'Missing fixture stock {loc}')
        committed = monotonic()
        commit_ms[i] = round((committed-deadline)*1000, 3)
        wanted = gold[loc]['quarantined' if blocked else 'clear']
        while monotonic() - committed < 2.5:
            value = await get_page(http, base, loc)
            if value == wanted:
                return monotonic() - committed
            if value not in gold[loc].values():
                raise AssertionError(f'incomplete page during convergence at {loc}')
            await asyncio.sleep(.1)
        return math.inf

    async def read(i, deadline):
        """Include scheduler lag in read latency and require a whole observed page."""
        tick = (offset * 3 + i) % 32
        loc = f'L{tick:02}'
        latest = offset + min(10 * duration - 1, int(i * 10 / 32))
        value = await get_page(http, base, loc)
        allowed = {gold[loc]['clear']} if latest < tick else set(gold[loc].values())
        if value not in allowed:
            raise AssertionError(f'invalid ranked page {loc}')
        return monotonic() - deadline

    async def sample_end():
        """Sample the cursor at the wall-clock boundary independently of outstanding requests."""
        await asyncio.sleep(max(0, start + duration - monotonic()))
        return monotonic(), await progress(http, base)

    writes, reads, (end, final) = await asyncio.gather(stream(duration * 10, 10, write),
        stream(duration * 32, 32, read), sample_end())
    delta = final['completed'] - initial['completed']
    if not draining and (final['building'] != 2 or (rate == 0 and delta != 0)
                         or (rate and not 0 < delta <= rate * duration + 1)):
        raise AssertionError(f'backfill budget {rate}: {initial} -> {final}')
    if not all(math.isfinite(x) for x in writes) or p99(writes) > 2000 or p99(reads) > 250:
        raise AssertionError(f'freshness/{rate}: reads={p99(reads)} ms writes={p99(writes)} ms')
    raw.write(json.dumps(dict(offset=offset, rate=rate, duration=duration, start=initial, end=final,
                              scheduledCommitMs=commit_ms, readMs=[round(x*1000, 3) for x in reads],
                              visibilityMs=[round(x*1000, 3) for x in writes])) + '\n')
    return dict(rate=rate, completed=delta, seconds=round(end-start, 3), pagesPerSecond=round(delta/(end-start),2),
                reads=len(reads), writes=len(writes), readP99Ms=p99(reads), visibilityP99Ms=p99(writes))


async def alias_target(http, url):
    """Return the physical index to which Elasticsearch actually routes page reads."""
    async with http.get(url + '/_alias/pages') as response:
        response.raise_for_status()
        names = list(await response.json())
        if len(names) != 1:
            raise AssertionError(f'Expected one active index, found {names}')
        return names[0]


async def trial(host, binary, arm, scale, folder):
    """Qualify one fresh run including a process kill, a retained checkpoint and a cold final read."""
    folder.mkdir(parents=True)
    gold = json.loads((HERE.parent / 'golden.json').read_text())['pages']
    with ExitStack() as stack:
        pg, original, dsn, app_port = stack.enter_context(hosts(host / 'published', folder))
        network = pg.removesuffix('-pg')
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http, asyncpg.create_pool(dsn) as pool:
            await wait_ready(f'http://127.0.0.1:{app_port}', http)
            async with pool.acquire() as db:
                await seed(db, arm, scale - EXTRA)
                await extra_facts(db, arm)
                if await db.fetchval('SELECT count(*) FROM pick_orders') != scale:
                    raise RuntimeError('Unexpected order count')
            docker('stop', original)
            es = stack.enter_context(container(network, '--network-alias', 'elastic', '-p', '127.0.0.1::9200',
                '-e', 'discovery.type=single-node', '-e', 'xpack.security.enabled=false',
                '-e', 'ES_JAVA_OPTS=-Xms1g -Xmx1g', IMAGE))
            url = f'http://127.0.0.1:{port(es, "9200")}'
            await wait_elastic(http, url)
            common = ('-v', f'{binary}:/app:ro', '-e', 'ElasticUrl=http://elastic:9200')
            boot = ('-e', 'PageIndex=pages-g1', '-e', CONNECTION, NET, 'dotnet', '/app/Pages.dll', '--publish')
            with container(network, *common, *boot) as publisher:
                if docker('wait', publisher) != '0':
                    raise RuntimeError(docker('logs', publisher))
            serving = ('-p', '127.0.0.1::8080', '-e', 'PageIndex=pages')
            worker = stack.enter_context(container(network, *common, *serving, '-e', CONNECTION, '-e', 'IndexWorker=true',
                                                     NET, 'dotnet', '/app/Pages.dll'))
            base = f'http://127.0.0.1:{port(worker, "8080")}'
            try:
                await wait_ready(base, http)
                await control(http, base, 'POST', 16)
                samples = []
                raw = stack.enter_context(gzip.open(folder / 'windows.jsonl.gz', 'wt'))
                for phase, rate in enumerate((16, 4, 0, 32)):
                    if phase:
                        await control(http, base, 'PUT', rate)
                    samples.append(await window(http, base, pool, gold, phase * 60, rate, WINDOW, False, raw))
                    if await alias_target(http, url) != 'pages-g1':
                        raise AssertionError('Premature promotion')
                    if rate == 0:
                        paused = await progress(http, base)
                        # Select an actual backfilled page independently of the candidate's scan order.
                        async with http.post(url + '/pages-g2/_refresh') as refresh:
                            refresh.raise_for_status()
                        async with http.post(url + '/pages-g2/_search', json={
                            'size': 1, 'query': {'prefix': {'rows.orderId.keyword': 'B'}}}) as search:
                            search.raise_for_status()
                            hits = (await search.json())['hits']['hits']
                        if len(hits) != 1:
                            raise AssertionError('Candidate lacked an already-backfilled control')
                        repaired_key = hits[0]['_id']
                        if hits[0]['_source']['rows'] != [dict(orderId=repaired_key, priority=1)]:
                            raise AssertionError('Candidate control page differs')
                        docker('kill', worker)
                        await pool.execute("UPDATE pick_stock SET quarantined=true WHERE location='controls' AND sku='ok'")
                        await pool.execute("UPDATE pick_stock SET quarantined=true WHERE location=$1 AND sku='bulk'",
                                           repaired_key)
                        docker('start', worker)
                        base = f'http://127.0.0.1:{port(worker, "8080")}'
                        await wait_ready(base, http)
                        if await progress(http, base) != paused:
                            raise AssertionError('Paused candidate checkpoint changed across restart')
                        deadline = monotonic() + 30
                        while await get_page(http, base, 'controls') != digest([]):
                            if monotonic() >= deadline:
                                raise AssertionError('Missed offline commit')
                            await asyncio.sleep(.1)
                if samples[-1]['pagesPerSecond'] <= samples[1]['pagesPerSecond']:
                    raise AssertionError('Higher budget did not raise throughput')
                deadline = monotonic() + 600
                next_tick = 240
                while (await progress(http, base))['building'] is not None:
                    if monotonic() >= deadline:
                        raise AssertionError('Promotion deadline')
                    await window(http, base, pool, gold, next_tick, 32, 2, True, raw)
                    next_tick += 20
                if await alias_target(http, url) != 'pages-g2':
                    raise AssertionError('Replacement alias was not promoted')
                final = await progress(http, base)
                if final['completed'] != EXTRA + 33:
                    raise AssertionError(f'Incomplete baseline {final}')
            finally:
                (folder / 'worker.log').write_text(docker('logs', '--tail', '80', worker))
            with container(network, *common, *serving, NET, 'dotnet', '/app/Pages.dll') as cold:
                base = f'http://127.0.0.1:{port(cold, "8080")}'
                await wait_ready(base, http)
                expected = {f'B{i:04}': digest([dict(orderId=f'B{i:04}', priority=1)]) for i in range(EXTRA)}
                for i in range(32):
                    key = f'L{i:02}'
                    blocked = ((next_tick - 1 - i)//32) % 2 == 0
                    expected[key] = gold[key]['quarantined' if blocked else 'clear']
                expected[repaired_key] = digest([])
                expected.update(controls=digest([]), unknown=digest([]))
                for key, wanted in expected.items():
                    if await get_page(http, base, key) != wanted:
                        raise AssertionError(f'Promoted page differs: {key}')
            return dict(windows=samples, catchUpLocation=repaired_key, pausedCheckpoint=paused, promoted=final,
                        totalWrites=next_tick, totalScheduledReads=next_tick*32//10, finalPages=len(expected), finalPageHashes=digest(expected))


async def main(args):
    """Record evidence and classify setup errors separately from a named behavioral failure."""
    args.output.mkdir(parents=True)
    results = {}
    for scale, arms in [(100000, ('ef', 'cohesive')), (1000000, ('cohesive', 'ef'))]:
        for arm in arms:
            name = f'{scale}-{arm}'
            try:
                results[name] = await trial(args.hosts / arm, args.binaries / arm, arm, scale, args.output / name)
            except Exception as error:
                (args.output / 'failure.json').write_text(json.dumps(dict(trial=name, detail=str(error),
                    category='behavior' if isinstance(error, AssertionError) else 'infrastructure'), indent=2))
                raise
            (args.output / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
            print(name, 'passed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('hosts', 'binaries', 'output'):
        parser.add_argument(arg, type=lambda path: Path(path).resolve())
    asyncio.run(main(parser.parse_args()))
