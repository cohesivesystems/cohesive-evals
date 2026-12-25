"""Build paired step-zero hosts and check their public shipping contract against the same persisted seed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import shutil
import subprocess
from tempfile import TemporaryDirectory

from verify import Mismatch, expect, serve, shipping, state
from build import HOST_DLL, LIFECYCLE, ROOT, build, compile_suite, overlay
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def model_references(folder):
    """Compile the same inspector against this fixture's locked SDK and return its declared model identities."""
    with TemporaryDirectory(dir=folder, prefix='references-') as temporary:
        project = Path(temporary)
        for name in ('Suite.csproj', 'packages.lock.json'):
            shutil.copyfile(folder / 'Suite' / name, project / name)
        shutil.copyfile(ROOT / 'checkpoint/lifecycle-authoring/ModelReferences.cs', project / 'Program.cs')
        subprocess.run(['dotnet', 'restore', 'Suite.csproj', '--locked-mode'], cwd=project, check=True)
        subprocess.run(['dotnet', 'build', '--no-restore'], cwd=project, check=True)
        result = subprocess.check_output(['dotnet', 'run', '--no-build'], cwd=project, text=True)
        return json.loads(result)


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


def qualify_host(folder, arm, pg, output, seed, oracle, packing=None):
    """Exercise one canonical host under its run label and return the independent gate counts."""
    pg.condition = arm
    checks = []
    suite = folder / 'Suite'
    for filename in ('Adapter.cs', 'Cases.cs'):
        (suite / filename).unlink(missing_ok=True)
    shutil.copyfile(LIFECYCLE / 'Program.cs', suite / 'Program.cs')
    shutil.copyfile(LIFECYCLE / f'submissions/{folder.name}.cs', suite / 'Submission.cs')
    compile_suite(folder)
    expect('retained-offline-sequences', oracle['differences'](folder, oracle['coverage']()), [], checks)
    capture('docker', 'exec', pg.container, 'createdb', '-U', 'postgres', arm)
    env = dict(os.environ, ConnectionStrings__Orders=f'Host=127.0.0.1;Port={pg.port};Database={arm};Username=postgres;Password=fixture-only')
    run('dotnet', str(folder / HOST_DLL), '--seed', str(seed), env=dict(env, FULFILLMENT_SETUP='1'))
    with serve(folder, output, env) as api:
        route_checks = lifecycle_routes(api, packing) if packing else []
        expect('pack', shipping(api, 'pack'), (200, dict(id='legacy', status='Packed')), checks)
        expect('hold', shipping(api, 'hold'), (200, state(3, True)), checks)
        expect('ship-held', shipping(api, 'ship', 1), (409, dict(code='NotShippable')), checks)
    with serve(folder, output, env) as api:
        expect('restart-held', shipping(api), (200, state(3, True)), checks)
        expect('release', shipping(api, 'release'), (200, state(3, False)), checks)
        expect('ship-one', shipping(api, 'ship', 1), (200, state(2, False)), checks)
        expect('ship-final-two', shipping(api, 'ship', 2), (200, state(0, False, status='Shipped')), checks)
    invariant_dir = output / f'{arm}-invariants'
    subprocess.run([sys.executable, str(ROOT.parent/'verification/verify.py'), '--condition', folder.name,
                    '--suite', 'invariants', '--fixtures', str(folder.parent), '--output', str(invariant_dir)], check=True)
    return dict(assertions=checks, lifecycleRoutes=route_checks, paths=len(oracle['coverage']()),
                        invariantReport=f'{arm}-invariants/report.json')


def qualify(output, *, replay=None):
    """Record offline coverage and restart observations, with each arm in its own PostgreSQL database."""
    with verification_run(output, 'sequence-zero', Mismatch) as pg:
        cohesive = build(output / 'pair', replay=replay)
        if replay:
            inspector = ROOT / 'checkpoint/lifecycle-authoring'
            actual = model_references(cohesive)
            (output / 'model.json').write_text(json.dumps(actual, indent=2) + '\n')
            expect('retained-model-identities', actual, json.loads((inspector / 'reference-model.json').read_text()), [])
        conventional = cohesive.parent / 'conventional'
        overlay(conventional, LIFECYCLE / 'reference/conventional.patch')
        overlay(conventional, ROOT / 'checkpoint/conventional.patch')
        oracle = runpy.run_path(str(LIFECYCLE / 'grade.py'))
        results = {}
        seed = output / 'legacy.json'
        packing = runpy.run_path(str(ROOT.parent / 'evolution/packed/packing_checks.py')) if replay else None
        orders = packing['fixture']()['orders'] if packing else []
        orders.append(dict(id='legacy', status='Submitted', remaining=3))
        seed.write_text(json.dumps(dict(orders=orders, inventory=[], reservations=[])))
        for folder in (conventional, cohesive):
            arm = folder.name
            results[arm] = qualify_host(folder, arm, pg, output, seed, oracle, packing)
        baseline = json.loads((output/'conventional-invariants/report.json').read_text())
        model = json.loads((output/'cohesive-invariants/report.json').read_text())
        expect('matched-settled-invariant-observations', model['invariantSequences'],
               baseline['invariantSequences'], checks=[])
        # Hash the files that drive the independent gates so a rewind can verify its oracle.
        graders = [LIFECYCLE/'grade.py', ROOT/'verify.py', ROOT/'checkpoint_pair.py',
                   ROOT.parent/'verification/verify.py', ROOT.parent/'verification/invariants.py']
        if packing:
            graders.extend([ROOT.parent / 'evolution/packed/packing_checks.py',
                            inspector / 'ModelReferences.cs', inspector / 'reference-model.json'])
        (output/'oracle-sha256.json').write_text(json.dumps({
            str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in graders
        }, indent=2)+'\n')
        pg.report(results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument('--typed-host', dest='replay', action='store_const', const='typed-host')
    replay.add_argument('--lifecycle-authoring', dest='replay', action='store_const', const='lifecycle-authoring')
    args = parser.parse_args()
    qualify(args.output.resolve(), replay=args.replay)
