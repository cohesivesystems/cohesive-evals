"""Capture PostgreSQL's executed pick-list plan from a diagnostic copy of the measured HTTP host."""
import asyncio
from contextlib import contextmanager
import json
import subprocess
from time import monotonic

import aiohttp
from fixture import NET, docker, port


@contextmanager
def instrumented_host(app):
    """Start the same binary on the same database with auto_explain for this client's sessions only."""
    name = app + '-plan'
    network, = json.loads(docker('inspect', '-f', '{{json .NetworkSettings.Networks}}', app))
    pg = network + '-pg'
    connection, = [v for v in json.loads(docker('inspect', '-f', '{{json .Config.Env}}', app))
                   if v.startswith('ConnectionStrings__Orders=')]
    options = ('-c session_preload_libraries=auto_explain -c auto_explain.log_min_duration=0 '
               '-c auto_explain.log_analyze=on -c auto_explain.log_buffers=on -c auto_explain.log_format=json')
    docker('run', '-d', '--name', name, '--network', network, '--volumes-from', app + ':ro',
           '--cpus', '2', '--memory', '2g', '-p', '127.0.0.1::8080',
           '-e', connection + ';Options=' + options, '-e', 'Logging__LogLevel__Default=Warning',
           NET, 'dotnet', '/app/Fulfillment.Application.dll')
    try:
        yield pg, 'http://127.0.0.1:' + str(port(name, '8080'))
    finally:
        docker('rm', '-f', name)


def executed_plans(pg):
    """Decode auto_explain JSON records from PostgreSQL's container log, including stderr."""
    log = subprocess.run(['docker', 'logs', pg], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, check=True, timeout=30).stdout
    decoder = json.JSONDecoder()
    plans = []
    for chunk in log.split('plan:\n')[1:]:
        record, _ = decoder.raw_decode(chunk.lstrip())
        if 'pick_orders' in record['Query Text'] and record['Query Text'].lstrip().startswith('SELECT'):
            plans.append(record)
    return plans


async def capture(pg, base, client):
    """Issue one real GET and require one new matching analyzed command from that request."""
    before = len(executed_plans(pg))
    async with client.get(base + '/locations/L00/pick-list') as response:
        response.raise_for_status()
        rows = await response.json()
    if len(rows) != 50:
        raise AssertionError(f'Expected a full diagnostic page, observed {len(rows)} rows')
    deadline = monotonic() + 5
    while monotonic() < deadline:
        observed = executed_plans(pg)[before:]
        if observed:
            plan, = observed
            return json.dumps([plan], indent=2)
        await asyncio.sleep(.05)
    raise RuntimeError('PostgreSQL did not report the executed HTTP query')


async def wait_ready(base, client):
    """Wait on an unmapped route so setup never issues a pick-list query."""
    deadline = monotonic() + 30
    while monotonic() < deadline:
        try:
            async with client.get(base + '/health-unmapped') as response:
                if response.status == 404:
                    return
        except (OSError, aiohttp.ClientError):
            pass
        await asyncio.sleep(.1)
    raise RuntimeError('Plan-capture host readiness deadline')
