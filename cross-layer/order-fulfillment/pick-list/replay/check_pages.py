"""Verify every frozen page transition without load, separately from deadline observations."""
import argparse
import asyncio
from itertools import islice
import json
from pathlib import Path
import sys
from time import monotonic

import aiohttp
import asyncpg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fixture import hosts, seed, mutate
from qualify import GOLD, LOCATIONS
from workload import digest, freeze, trace


async def check(build, output, scale, arm):
    """Exercise baseline pages, all 128 location/phase changes and the six adverse fixtures."""
    folder = output / str(scale)
    folder.mkdir(parents=True)
    observations = []
    with hosts(build/'cohesive/published', folder) as (_, _, dsn, http_port):
        db = await asyncpg.connect(dsn)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as client:
            async def observe(location, phase):
                """Compare a whole HTTP response to its frozen canonical hash."""
                url = f'http://127.0.0.1:{http_port}/locations/{location}/pick-list'
                async with client.get(url) as reply:
                    reply.raise_for_status()
                    actual = digest(await reply.json())
                expected = GOLD['pages'][location][phase]
                if actual != expected:
                    raise AssertionError(f'{scale} {location} phase {phase}: {actual} != {expected}')
                observations.append([location, phase, actual])

            deadline = monotonic() + 30
            while True:
                try:
                    await observe('unknown', 0)
                    break
                except (OSError, aiohttp.ClientError):
                    if monotonic() >= deadline:
                        raise
                    await asyncio.sleep(.1)
            await seed(db, arm, scale)
            for location in [*LOCATIONS, 'controls', 'unknown']:
                await observe(location, 0)
            for index, change in enumerate(islice(trace(), 128)):
                await mutate(db, change)
                await observe(change[0], index//32+1)
        await db.close()
    return observations


async def main(build, output, arm):
    """Keep the two scales serial and record all observed hashes."""
    if freeze() != GOLD:
        raise ValueError('Frozen oracle drift')
    results = {}
    for scale in (100000, 1000000):
        results[scale] = await check(build, output, scale, arm)
    (output/'controls.json').write_text(json.dumps(results, separators=(',', ':'))+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--arm', choices=('ef', 'cohesive'), default='cohesive')
    args = parser.parse_args()
    asyncio.run(main(args.build.resolve(), args.output.resolve(), args.arm))
