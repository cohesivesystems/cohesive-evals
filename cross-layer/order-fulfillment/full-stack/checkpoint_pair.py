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

from verify import Mismatch, expect, serve, shipping, state
from build import HOST_DLL, LIFECYCLE, ROOT, build, compile_suite, overlay
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def qualify_host(folder, arm, pg, output, seed, oracle):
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
    return dict(assertions=checks, paths=len(oracle['coverage']()),
                        invariantReport=f'{arm}-invariants/report.json')


def qualify(output, *, typed_host=False):
    """Record offline coverage and restart observations, with each arm in its own PostgreSQL database."""
    with verification_run(output, 'sequence-zero', Mismatch) as pg:
        cohesive = build(output / 'pair', typed_host=typed_host)
        conventional = cohesive.parent / 'conventional'
        overlay(conventional, LIFECYCLE / 'reference/conventional.patch')
        overlay(conventional, ROOT / 'checkpoint/conventional.patch')
        oracle = runpy.run_path(str(LIFECYCLE / 'grade.py'))
        results = {}
        seed = output / 'legacy.json'
        seed.write_text(json.dumps(dict(orders=[dict(id='legacy', status='Submitted', remaining=3)],
                                        inventory=[], reservations=[])))
        for folder in (conventional, cohesive):
            arm = folder.name
            results[arm] = qualify_host(folder, arm, pg, output, seed, oracle)
        baseline = json.loads((output/'conventional-invariants/report.json').read_text())
        model = json.loads((output/'cohesive-invariants/report.json').read_text())
        expect('matched-settled-invariant-observations', model['invariantSequences'],
               baseline['invariantSequences'], checks=[])
        # Hash the files that drive the independent gates so a rewind can verify its oracle.
        graders = [LIFECYCLE/'grade.py', ROOT/'verify.py', ROOT/'checkpoint_pair.py',
                   ROOT.parent/'verification/verify.py', ROOT.parent/'verification/invariants.py']
        (output/'oracle-sha256.json').write_text(json.dumps({
            str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in graders
        }, indent=2)+'\n')
        pg.report(results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--typed-host', action='store_true', help='Replay step zero with the typed Cohesive SDK overlay.')
    args = parser.parse_args()
    qualify(args.output.resolve(), typed_host=args.typed_host)
