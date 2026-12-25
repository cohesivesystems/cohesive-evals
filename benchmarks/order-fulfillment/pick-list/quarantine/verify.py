"""Verify the frozen location-quarantine pages and capture the executed HTTP plans at both scales."""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import sys

import aiohttp
import asyncpg

from contract import LOCATIONS, STEPS, expected

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'replay'))
from analyze import summarize_plan
from fixture import hosts, seed
from reader_plan import capture, instrumented_host, wait_ready
from workload import digest


async def change_stock(db, change):
    """Commit one fixture change, including the first supply for a previously absent SKU."""
    field, loc, sku, value = change
    if field == 'units':
        await db.execute("""INSERT INTO pick_stock(location, sku, units) VALUES ($1,$2,$3)
            ON CONFLICT(location,sku) DO UPDATE SET units=excluded.units""", loc, sku, value)
    elif field == 'quarantined':
        count = await db.execute('UPDATE pick_stock SET quarantined=$3 WHERE location=$1 AND sku=$2',
                                 loc, sku, value)
        if count != 'UPDATE 1':
            raise RuntimeError(f'Missing frozen stock row: {loc}/{sku}')
    else:
        raise ValueError(f'Unknown fixture mutation {field}')


async def trial(build, folder, arm, scale, gold):
    """Require every complete ordered page and all three actual index scans on a fresh database."""
    folder.mkdir(parents=True)
    pages, plans = {}, {}
    with hosts(build / arm / 'published', folder) as (_, app, dsn, port):
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)))
            base = f'http://127.0.0.1:{port}'
            await wait_ready(base, client)
            db = await asyncpg.connect(dsn)
            stack.push_async_callback(db.close)
            await seed(db, arm, scale)
            count = await db.fetchval('SELECT count(*) FROM pick_orders')
            if count != scale:
                raise RuntimeError(f'Incomplete fixture: {count} orders')
            pg, instrumented = stack.enter_context(instrumented_host(app))
            await wait_ready(instrumented, client)
            for name, change in STEPS:
                if change:
                    await change_stock(db, change)
                pages[name] = {}
                for loc in LOCATIONS:
                    async with client.get(f'{base}/locations/{loc}/pick-list') as response:
                        if response.status != 200:
                            raise AssertionError(f'{name}/{loc}: expected 200, got {response.status}')
                        observed = digest(await response.json())
                    if observed != gold['pages'][name][loc]:
                        raise AssertionError(f'{name}/{loc}: unexpected page {observed}')
                    pages[name][loc] = observed
                if name in gold['candidates']:
                    plan_file = folder / f'{name}.json'
                    plan_file.write_text(await capture(pg, instrumented, client))
                    plan = summarize_plan(plan_file, 'orders' if arm == 'ef' else 'cohesive_orders')
                    actual = (plan['orderIndex'], plan['orderLoops'], plan['returned'], plan['orderRowsPerLoop'],
                              plan['rejectedPerLoop'], plan['sortInput'])
                    if actual != ('pick_queue', 1, 50, 50, gold['candidates'][name] - 50, None):
                        raise AssertionError(f'{name}: unexpected queue scan {plan}')
                    plans[name] = plan
    (folder / 'observations.json').write_text(json.dumps(dict(pages=pages, plans=plans), indent=2) + '\n')


async def run(build, output):
    """Audit the pre-implementation freeze, retain independent failures, and fail the panel on any error."""
    gold = json.loads((HERE / 'golden.json').read_text())
    if gold != expected():
        raise RuntimeError('Frozen quarantine oracle drift')
    failures = []
    for scale, arms in [(100000, ('ef', 'cohesive')), (1000000, ('cohesive', 'ef'))]:
        for arm in arms:
            folder = output / f'{scale}-{arm}'
            try:
                await trial(build, folder, arm, scale, gold)
                print(f'{folder.name}: passed', flush=True)
            except Exception as error:
                category = 'behavior' if isinstance(error, AssertionError) else 'infrastructure'
                failure = dict(category=category, detail=str(error))
                (folder / 'failure.json').write_text(json.dumps(failure))
                failures.append((folder.name, failure))
    if failures:
        raise RuntimeError(failures)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.build.resolve(), args.output.resolve()))
