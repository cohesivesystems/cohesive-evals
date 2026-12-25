"""Public lifecycle checks shared by the paired and standalone v1 checkpoints."""


class Mismatch(AssertionError):
    """Name a failed observable contract separately from infrastructure errors."""

    def __init__(self, name, expected, actual):
        """Record the failed obligation and its public evidence."""
        self.assertion = name
        super().__init__(f'{name}: expected {expected!r}, got {actual!r}')


def expect(name, actual, expected, checks):
    """Record a named passing observation or fail with the actual result."""
    if actual != expected:
        raise Mismatch(name, expected, actual)
    checks.append(name)


def state(remaining, held, released=None, status='Packed'):
    """Expected shipping observation for the one carried order, in either public schema."""
    view = dict(id='legacy', status=status, held=held, remaining=remaining)
    if released is not None:
        view['released'] = released
    return view


def shipping(client, command='shipping', quantity=None, key='legacy'):
    """Call a shipping command or read the state of the selected order."""
    return client.request('GET' if command == 'shipping' else 'POST', f'/orders/{key}/{command}',
                          None if quantity is None else {'quantity': quantity})


def lifecycle_routes(api, packing):
    """Compare each route's status and body with the independent packed lifecycle table."""
    checks = []
    for state, commands in packing['TABLE'].items():
        for command in commands:
            order = f'packed-{state}-{command}'
            expected, _ = packing['decision'](order, state, command)
            expect(f'{state}-{command}', api.request('POST', f'/orders/{order}/{command}'), expected, checks)
    for command in packing['TABLE']['Draft']:
        expect(f'missing-{command}', api.request_bytes('POST', f'/orders/missing/{command}'), (404, b''), checks)
    return checks


def before_restart(api, checks):
    """Pack, hold and attempt a denied shipment before stopping the host."""
    expect('pack', shipping(api, 'pack'), (200, dict(id='legacy', status='Packed')), checks)
    expect('hold', shipping(api, 'hold'), (200, state(3, True)), checks)
    expect('ship-held', shipping(api, 'ship', 1), (409, dict(code='NotShippable')), checks)


def after_restart(api, checks):
    """Inspect the carried order before allowing and completing both shipments."""
    expect('restart-held', shipping(api), (200, state(3, True)), checks)
    expect('release', shipping(api, 'release'), (200, state(3, False)), checks)
    expect('ship-one', shipping(api, 'ship', 1), (200, state(2, False)), checks)
    expect('ship-final-two', shipping(api, 'ship', 2), (200, state(0, False, status='Shipped')), checks)
