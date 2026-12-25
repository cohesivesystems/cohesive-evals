"""Shared disposable Elasticsearch deployment and readiness for the external-page pilots."""
import asyncio
from contextlib import contextmanager
from uuid import uuid4

import aiohttp

from fixture import docker

IMAGE = 'docker.elastic.co/elasticsearch/elasticsearch@sha256:b21843a4a2efafcb0475ead137ce0a669fca412739694de833a2697f121a87b9'


@contextmanager
def container(network, *args):
    """Run a private capped pilot container and remove it and its anonymous volumes on exit."""
    name = 'pages-' + uuid4().hex[:12]
    docker('run', '-d', '--name', name, '--network', network, '--cpus', '2', '--memory', '2g',
           '--memory-swap', '2g', *args)
    try:
        yield name
    finally:
        docker('rm', '-fv', name)


async def wait_elastic(client, url):
    """Wait for a usable single-node cluster or classify its readiness deadline as setup failure."""
    for _ in range(240):
        try:
            async with client.get(url + '/_cluster/health') as response:
                if response.status == 200 and (await response.json())['status'] in ('green', 'yellow'):
                    return
        except (aiohttp.ClientError, OSError):
            pass
        await asyncio.sleep(.25)
    raise RuntimeError('Elasticsearch readiness deadline')
