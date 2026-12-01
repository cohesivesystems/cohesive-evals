"""Run the frozen controls and measured workload against the compiled relation at both scales."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qualify import GOLD, ROOT, freeze, run_one
from fixture import docker, mutate


async def explain(db, app, out, read_plan=None):
    """Compare actual bound invocations on identical populated and shortage snapshots."""
    baseline = (ROOT / 'candidate/pick-list.sql').read_text()
    async def capture(label):
        """Capture native and replay executor row/loop counts for location L00."""
        sql_plan = await db.fetchval('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+baseline, 'L00')
        (out / f'sql-{label}.json').write_text(sql_plan)
        typed_plan = await read_plan() if read_plan else docker('exec', app, 'dotnet', '/app/Fulfillment.Application.dll', '--explain')
        (out / f'typed-{label}.json').write_text(typed_plan)
        return typed_plan
    initial = await capture('initial')
    await mutate(db, ('L00','stock','shared',0))
    try:
        await capture('shortage')
    finally:
        await mutate(db, ('L00','stock','shared',8))
    return initial


async def explain_reader(db, app, out):
    """Capture both states on an HTTP host with isolated server-side instrumentation."""
    from reader_plan import capture, instrumented_host, wait_ready
    with instrumented_host(app) as (pg, base):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as client:
            await wait_ready(base, client)
            return await explain(db, app, out, lambda: capture(pg, base, client))


async def run(build, output, smoke, arm, reader=False):
    """Keep each failed trial and continue the panel, retaining its original failure category."""
    if freeze() != GOLD:
        raise ValueError('Frozen oracle drift')
    failures = []
    for scale in (100000, 1000000):
        for repetition in range(1, 2 if smoke else 4):
            folder = output / f'{scale}-{repetition}-{arm}'
            print(folder.name, flush=True)
            try:
                await run_one(arm, scale, build, folder, smoke, explain=explain_reader if reader else explain, retain_failed_samples=True)
            except Exception as error:
                category = 'behavior' if isinstance(error, AssertionError) else 'infrastructure'
                (folder / 'failure.json').write_text(json.dumps(dict(category=category, detail=str(error))))
                failures.append((folder.name, category, str(error)))
    if failures:
        raise RuntimeError(failures)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--arm', choices=('ef', 'cohesive'), default='cohesive')
    parser.add_argument('--reader', action='store_true', help='Capture the executed HTTP query with auto_explain')
    args = parser.parse_args()
    asyncio.run(run(args.build.resolve(), args.output.resolve(), args.smoke, args.arm, args.reader))
