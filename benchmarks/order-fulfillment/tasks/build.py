"""Materialize the pinned lifecycle host at either full-stack checkpoint."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
LIFECYCLE = ROOT.parent / 'lifecycle-sequences'
shipping = runpy.run_path(str(ROOT.parent / 'partial-shipping/fixture.py'))
APP = shipping['APP']
HOST_DLL = APP / 'bin/Debug/net10.0/Fulfillment.Application.dll'
compile_suite = shipping['compile_suite']


def overlay(folder, patch):
    """Apply a versioned source delta; mismatched inputs fail the build."""
    # A fixture under artifacts/ may be inside the evaluator's Git tree.
    # Otherwise Git interprets diff --git paths relative to that tree and
    # silently skips every path outside the fixture's subdirectory.
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(folder.resolve().parent))
    subprocess.run(['git', 'apply', str(patch)], cwd=folder, env=env, check=True)


CHECKPOINT_PATCHES = {
    'typed-host': ('typed-host',),
    'lifecycle-authoring': ('typed-host', 'lifecycle-authoring'),
}


def build(output, evolved=False, *, relock=False, shippable=False, typed_host=False, replay=None):
    """Build the selected checkpoint from pinned packages and locks, failing on any mismatched overlay."""
    if typed_host:
        if replay is not None:
            raise ValueError("Choose one checkpoint replay.")
        replay = 'typed-host'
    if replay is not None and (replay not in CHECKPOINT_PATCHES or evolved):
        raise ValueError(f"Unknown or incompatible step-zero replay: {replay}")
    if shippable and not evolved:
        raise ValueError("Shippable quantity requires the partial-release checkpoint.")
    stage = ROOT / 'partial-release' if evolved else LIFECYCLE / 'replay'
    if replay:
        stage = ROOT / 'checkpoint' / replay
    if shippable:
        stage = ROOT / 'shippable'
    shipping['fixtures'](output, stage=stage, relock=relock)
    folder = output / 'cohesive'
    overlay(folder, LIFECYCLE / 'reference/cohesive.patch')
    overlay(folder, ROOT / 'checkpoint/host.patch')
    # The inherited manifest describes the Packed fixture. Publish the SDK actually restored to the verifier.
    shutil.copyfile(stage / 'sdk/dependency-manifest.json', folder / 'dependency-manifest.json')
    for delta in CHECKPOINT_PATCHES.get(replay, ()):
        overlay(folder, ROOT / 'checkpoint' / delta / 'host.patch')
    if evolved:
        overlay(folder, ROOT / 'partial-release/host.patch')
        for name in ['Cases.cs', 'Adapter.cs']:
            (folder / 'Suite' / name).unlink()
        shutil.copyfile(ROOT / 'partial-release/SequenceRunner.cs', folder / 'Suite/Program.cs')
    if shippable:
        overlay(folder, ROOT / "shippable/host.patch")
    compile_suite(folder)
    return folder


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--partial-release', action='store_true')
    parser.add_argument('--shippable', action='store_true')
    args = parser.parse_args()
    build(args.output.resolve(), args.partial_release or args.shippable, shippable=args.shippable)
