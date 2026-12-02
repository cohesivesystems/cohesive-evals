"""Exercise typed publication on a disposable PostgreSQL fixture and grade every replacement independently."""
import argparse
import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlparse

import aiohttp
import asyncpg

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1]
sys.path[:0] = [str(PILOT), str(PILOT / 'replay')]
from fixture import hosts, seed
from reader_plan import wait_ready
from workload import digest, fixture, page


def expected():
    """Calculate the exact publications and affected keys for the audit's committed changes."""
    orders, stock = fixture()
    pages = {loc: page(orders, stock, loc) for loc in sorted({o.location for o in orders.values()})}
    result = {'baseline': pages}
    del stock['L00', 'shared']
    result['quarantine'] = {'L00': page(orders, stock, 'L00')}
    stock['L00', 'shared'] = 8
    result['release'] = {'L00': pages['L00']}
    order = orders['O00089']
    orders[order.id] = replace(order, location='L01')
    result['move-order'] = {loc: page(orders, stock, loc) for loc in ('L00', 'L01')}
    old, new = orders['O00099'], orders['O01099']
    orders[old.id] = replace(old, lines=())
    orders[new.id] = replace(new, lines=new.lines + old.lines)
    result['move-line'] = {loc: page(orders, stock, loc) for loc in ('L00', 'L01')}
    result['empty'] = {'controls': []}
    return result


async def verify(host, output):
    """Build the audit, seed a clean database, and distinguish runner failures from incorrect pages."""
    output.mkdir(parents=True)
    project = host / 'src/Fulfillment.Application/Fulfillment.Application.csproj'
    args = [str(HERE / 'Audit.csproj'), f'-p:PickListProject={project}']
    subprocess.run(['dotnet', 'restore', *args, '--configfile', str(host / 'NuGet.config')], check=True)
    subprocess.run(['dotnet', 'build', *args, '--no-restore', '-c', 'Release'], check=True)
    with hosts(host / 'published', output) as (_, _, dsn, port):
        async with aiohttp.ClientSession() as client:
            await wait_ready(f'http://127.0.0.1:{port}', client)
        db = await asyncpg.connect(dsn)
        try:
            await seed(db, 'cohesive', 100000)
        finally:
            await db.close()
        url = urlparse(dsn)
        connection = f'Host={url.hostname};Port={url.port};Database=orders;Username=postgres;Password=fixture'
        stdout = subprocess.check_output(['dotnet', str(HERE / 'bin/Release/net10.0/Audit.dll')],
                                         env={**os.environ, 'AUDIT_DATABASE': connection}, text=True)
    actual = json.loads(stdout)
    gold = expected()
    if actual.keys() != gold.keys():
        raise AssertionError('Publication audit stages differ')
    for stage, pages in gold.items():
        if digest(actual[stage]) != digest(pages):
            raise AssertionError(f'{stage}: changed keys or complete ordered rows differ')
    evidence = {stage: {key: digest(rows) for key, rows in pages.items()} for stage, pages in actual.items()}
    (output / 'result.json').write_text(json.dumps(evidence, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    asyncio.run(verify(args.host.resolve(), args.output.resolve()))
