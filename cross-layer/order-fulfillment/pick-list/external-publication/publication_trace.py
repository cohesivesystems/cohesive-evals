"""Independent location-page expectations and ordered commit trace for external publication."""
import hashlib
import json
from pathlib import Path
import sys

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
from workload import digest, fixture, page

LOCATIONS = tuple(f'L{i:02}' for i in range(32))
WRITES = 6000


def commits():
    """Yield one effective quarantine or release per commit, cycling through locations."""
    for i in range(WRITES):
        yield LOCATIONS[i % len(LOCATIONS)], i // len(LOCATIONS) % 2 == 0


def freeze():
    """Compute page hashes from independent facts and hash every ordered write with its expected page."""
    orders, stock = fixture()
    pages = {}
    for location in LOCATIONS:
        initial = page(orders, stock, location)
        remaining = {key: order for key, order in orders.items() if order.location != location
                     or all(sku != 'shared' for sku, _ in order.lines)}
        quarantined = page(remaining, stock, location)
        initial_ids = {row['orderId'] for row in initial}
        quarantined_ids = {row['orderId'] for row in quarantined}
        if len(initial) != 50 or len(quarantined) != 50 or len(initial_ids - quarantined_ids) != 8:
            raise ValueError(f'Fixture no longer exercises an eight-order refill in {location}')
        pages[location] = dict(clear=digest(initial), quarantined=digest(quarantined))
    stream = hashlib.sha256()
    for location, blocked in commits():
        row = [location, 'shared', blocked, pages[location]['quarantined' if blocked else 'clear']]
        stream.update((json.dumps(row, separators=(',', ':')) + '\n').encode())
    return dict(writes=WRITES, traceSha256=stream.hexdigest(), pages=pages)


if __name__ == '__main__':
    result = freeze()
    expected = json.loads(Path(__file__).with_name('golden.json').read_text())
    if result != expected:
        raise SystemExit('External publication freeze mismatch')
    print(f"{result['writes']} commits, {len(result['pages'])} locations, {result['traceSha256']}")
