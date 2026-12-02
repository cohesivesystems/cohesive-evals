"""Build the replay from a copy of the locked Cohesive baseline and export its actual SQL invocation."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def install_sdk(folder, app, pin):
    """Verify the published packages and install the replay's frozen project lock."""
    manifest = json.loads((pin / 'dependency-manifest.json').read_text())
    for entry in manifest['packages']:
        package = pin / 'sdk' / entry['file']
        if hashlib.sha256(package.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError(f'Package checksum mismatch: {package.name}')
        shutil.copyfile(package, folder / 'packages' / package.name)
    project = app / 'Fulfillment.Application.csproj'
    original = json.loads((folder / 'dependency-manifest.json').read_text())['packageVersion']
    project.write_text(project.read_text().replace(f'[{original}]', f"[{manifest['packageVersion']}]"))
    shutil.copyfile(pin / 'packages.lock.json', app / 'packages.lock.json')


def build(baseline, output, variant=None, quarantine=False):
    """Replace only the read endpoint on a disposable host, optionally installing the ranked compiler SDK."""
    folder = output / 'cohesive'
    shutil.copytree(baseline / 'cohesive', folder, ignore=shutil.ignore_patterns('bin', 'obj', 'published'))
    app = folder / 'src/Fulfillment.Application'
    if variant:
        install_sdk(folder, app, HERE / variant)
    source_folder = HERE / 'linq' if variant == 'linq' else HERE
    shutil.copyfile(source_folder / 'PickList.cs', app / 'PickList.cs')
    shutil.copyfile(HERE / 'sources.sql', app / 'sources.sql')
    if quarantine:
        if variant != 'linq':
            raise ValueError('Quarantine uses the typed LINQ reader checkpoint')
        subprocess.run(['git', 'apply', '--no-index', str(HERE.parent / 'quarantine/cohesive.patch')], cwd=app, check=True)
    program = app / 'Program.cs'
    anchor = 'var builder = WebApplication.CreateBuilder(args);'
    source = program.read_text()
    if source.count(anchor) != 1:
        raise ValueError('G0 startup changed')
    if variant != 'linq':
        diagnostics = ('if (args is ["--describe", var directory]) { PickList.Describe(directory); return; }\n'
                       'if (args is ["--explain"]) { await PickList.Explain(Environment.GetEnvironmentVariable("ConnectionStrings__Orders")!); return; }')
        program.write_text(source.replace(anchor, diagnostics + '\n' + anchor))
    published = folder / 'published'
    subprocess.run(['dotnet', 'restore', '--locked-mode'], cwd=app, check=True)
    subprocess.run(['dotnet', 'publish', '--no-restore', '-c', 'Release', '-p:UseAppHost=false',
                    '-o', str(published)], cwd=app, check=True)
    schema = (baseline / 'cohesive/published/pick-schema.sql').read_text()
    if quarantine:
        schema += (HERE.parent / 'quarantine/stock.sql').read_text()
    (published / 'pick-schema.sql').write_text(schema + (app / 'sources.sql').read_text())
    if variant != 'linq':
        subprocess.run(['dotnet', str(published / 'Fulfillment.Application.dll'), '--describe', str(output)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    sdk = parser.add_mutually_exclusive_group()
    sdk.add_argument('--ranked', dest='variant', action='store_const', const='ranked')
    sdk.add_argument('--linq', dest='variant', action='store_const', const='linq')
    parser.add_argument('--quarantine', action='store_true')
    args = parser.parse_args()
    build(args.baseline.resolve(), args.output.resolve(), args.variant, args.quarantine)
