"""Deploy the scaled Cohesive projection alongside the retained whole-unit index."""
import json
import time

from verify import app, command
from warehouse_search import URL, request

PUBLIC = "warehouse-pick-pages"
NEXT = PUBLIC + "-milli"


def promote(host):
    """Request the new binding once, then atomically repoint the public read alias."""
    path = "/warehouse-publications"
    if app(host, path, "POST")[0] != 202:
        raise RuntimeError("Publication request failed")
    start = time.monotonic()
    while app(host, path) != (200, {"state": "Active"}):
        if time.monotonic() - start > 180:
            raise RuntimeError("New publication not ready")
        time.sleep(.25)
    old, new = (request(host, "/_alias/" + alias) for alias in (PUBLIC, NEXT))
    if any(status != 200 or len(indices) != 1 for status, indices in (old, new)):
        raise RuntimeError("Expected exactly one physical index behind each alias")
    previous, target = next(iter(old[1])), next(iter(new[1]))
    if previous != target:
        actions = [{"remove": dict(index=previous, alias=PUBLIC, must_exist=True)},
                   {"add": dict(index=target, alias=PUBLIC)}]
        reply = command(host, "curl", "-fsS", "--max-time", "10", "-H", "Content-Type: application/json",
                        "-d", json.dumps(dict(actions=actions)), URL + "/_aliases")
        if not json.loads(reply.stdout).get("acknowledged"):
            raise RuntimeError("Alias switch not acknowledged")
    return round(time.monotonic() - start, 3)
