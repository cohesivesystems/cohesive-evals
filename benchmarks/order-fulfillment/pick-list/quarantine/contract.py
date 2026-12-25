"""Freeze quarantine observations from the original fixture, independent of both candidates."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workload import digest, fixture, page

LOCATIONS = ('L00', 'L01', 'controls', 'unknown')
# Changes are (stock field, location, SKU, value); snapshots follow each commit.
STEPS = (
    ('initial', None),
    ('quarantine-a', ('quarantined', 'L00', 'shared', True)),
    ('quarantine-b', ('quarantined', 'L01', 'shared', True)),
    ('release-a', ('quarantined', 'L00', 'shared', False)),
    ('short-b', ('units', 'L01', 'shared', 0)),
    ('release-short-b', ('quarantined', 'L01', 'shared', False)),
    ('restock-b', ('units', 'L01', 'shared', 8)),
    ('supply-missing', ('units', 'controls', 'missing', 1)),
    ('quarantine-mixed', ('quarantined', 'controls', 'missing', True)),
    ('release-mixed', ('quarantined', 'controls', 'missing', False)),
    ('quarantine-duplicate', ('quarantined', 'controls', 'ok', True)),
    ('release-duplicate', ('quarantined', 'controls', 'ok', False)),
)
CANDIDATES = {'initial': 50, 'quarantine-a': 58, 'release-a': 50}


def expected():
    """Compute ordered HTTP hashes for each location after each committed change."""
    orders, stock = fixture()
    quarantined = set()
    observations = {}
    for name, change in STEPS:
        if change:
            field, location, sku, value = change
            key = (location, sku)
            if field == 'units':
                stock[key] = value
            elif value:
                quarantined.add(key)
            else:
                quarantined.discard(key)
        # An order with any quarantined line is ineligible, regardless of available units.
        eligible = {key: order for key, order in orders.items()
                    if all((order.location, sku) not in quarantined for sku, _ in order.lines)}
        observations[name] = {loc: digest(page(eligible, stock, loc)) for loc in LOCATIONS}
    return dict(pages=observations, candidates=CANDIDATES)


if __name__ == '__main__':
    print(json.dumps(expected(), indent=2))
